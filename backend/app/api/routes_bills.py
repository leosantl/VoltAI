import datetime
import uuid
from datetime import timezone
from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile, File as FastAPIFile, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.billing.bill_template_parser import BillParseError, parse_energy_bill_csv
from app.config import settings
from app.db import get_db_for_session
from app.models.bill_line_item import BillLineItem
from app.models.data_source import DataSource
from app.models.energy_bill import EnergyBill
from app.models.file import File
from app.models.ingestion_batch import IngestionBatch
from app.models.tariff import Tariff
from app.models.utility_account import UtilityAccount
from app.storage import get_file_storage
from app.billing.comparison import compare_bill
from app.models.site import Site
from app.models.utility_account import UtilityAccount as UtilityAccountForComparison

router = APIRouter(tags=["bills"])


def _bill_to_dict(bill: EnergyBill, line_items: list[BillLineItem]) -> dict:
    return {
        "id": str(bill.id), "organization_id": str(bill.organization_id),
        "utility_account_id": str(bill.utility_account_id),
        "ingestion_batch_id": str(bill.ingestion_batch_id),
        "reference_month": bill.reference_month.isoformat(), "issue_date": bill.issue_date.isoformat(),
        "due_date": bill.due_date.isoformat() if bill.due_date else None,
        "total_amount": str(bill.total_amount), "total_consumption": str(bill.total_consumption),
        "unit": bill.unit, "declared_tariff_modality": bill.declared_tariff_modality,
        "tariff_id": str(bill.tariff_id) if bill.tariff_id else None, "status": bill.status,
        "source_file_id": str(bill.source_file_id), "field_confidence": bill.field_confidence,
        "confirmed_by_user_id": str(bill.confirmed_by_user_id) if bill.confirmed_by_user_id else None,
        "confirmed_at": bill.confirmed_at.isoformat() if bill.confirmed_at else None,
        "line_items": [
            {"id": str(li.id), "description": li.description, "category": li.category,
             "quantity": str(li.quantity), "unit": li.unit, "unit_price": str(li.unit_price),
             "amount": str(li.amount)}
            for li in line_items
        ],
    }


@router.post("/energy-bills/import", status_code=status.HTTP_201_CREATED)
async def import_energy_bill(
    utility_account_id: uuid.UUID = Form(...),
    file: UploadFile = FastAPIFile(...),
    session: dict = Depends(require_permission("bills.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    utility_account = (await db.execute(
        select(UtilityAccount).where(UtilityAccount.id == utility_account_id,
                                      UtilityAccount.organization_id == organization_id)
    )).scalar_one_or_none()
    if utility_account is None:
        raise HTTPException(status_code=404, detail="utility account not found")

    content = await file.read()

    data_source = DataSource(organization_id=organization_id, type="spreadsheet",
                              name=f"bill-upload:{file.filename}")
    db.add(data_source)
    await db.flush()

    batch = IngestionBatch(organization_id=organization_id, data_source_id=data_source.id,
                            status="processing")
    db.add(batch)
    await db.flush()

    # The raw file is written to storage and recorded in `files` BEFORE any parsing is
    # attempted — M2-1's acceptance criterion ("arquivo original preservado em files, nunca
    # descartado após parse") holds even if the parse below fails completely.
    storage = get_file_storage()
    bucket_key = f"{organization_id}/bills/{batch.id}/{file.filename}"
    storage.save(bucket_key, content)
    source_file = File(
        organization_id=organization_id, bucket_key=bucket_key,
        original_filename=file.filename, mime_type=file.content_type or "text/csv",
        size_bytes=len(content), purpose="bill_source", ingestion_batch_id=batch.id,
    )
    db.add(source_file)
    await db.flush()

    try:
        parsed = parse_energy_bill_csv(content)
    except BillParseError as exc:
        batch.status = "failed"
        batch.error_summary = str(exc)
        batch.row_count = 0
        batch.error_count = 1
        await db.commit()
        return {"id": str(batch.id), "status": batch.status, "error_summary": batch.error_summary,
                "energy_bill_id": None}

    effective_tariffs = (await db.execute(
        select(Tariff).where(
            Tariff.utility_account_id == utility_account_id,
            Tariff.organization_id == organization_id,
            Tariff.effective_from <= parsed.issue_date,
            (Tariff.effective_to.is_(None)) | (Tariff.effective_to >= parsed.issue_date),
        )
    )).scalars().all()
    field_confidence = dict(parsed.field_confidence)
    tariff_id = None
    if len(effective_tariffs) == 1:
        tariff_id = effective_tariffs[0].id
        field_confidence["tariff_id"] = 1.0
    else:
        field_confidence["tariff_id"] = 0.0

    bill_status = (
        "under_review" if min(field_confidence.values()) < settings.bill_review_confidence_threshold
        else "imported"
    )
    bill = EnergyBill(
        organization_id=organization_id, utility_account_id=utility_account_id,
        ingestion_batch_id=batch.id, reference_month=parsed.reference_month,
        issue_date=parsed.issue_date, due_date=parsed.due_date, total_amount=parsed.total_amount,
        total_consumption=parsed.total_consumption, unit=parsed.unit,
        declared_tariff_modality=parsed.declared_tariff_modality, tariff_id=tariff_id,
        source_file_id=source_file.id, field_confidence=field_confidence, status=bill_status,
    )
    db.add(bill)
    await db.flush()

    line_items: list[BillLineItem] = []
    for item in parsed.line_items:
        line_item = BillLineItem(
            organization_id=organization_id, energy_bill_id=bill.id, description=item.description,
            category=item.category, quantity=item.quantity, unit=item.unit,
            unit_price=item.unit_price, amount=item.amount,
        )
        db.add(line_item)
        line_items.append(line_item)

    batch.row_count = len(parsed.line_items)
    batch.error_count = len(parsed.line_item_errors)
    batch.status = "partially_failed" if parsed.line_item_errors else "succeeded"
    if parsed.line_item_errors:
        batch.error_summary = "; ".join(e.reason for e in parsed.line_item_errors[:5])
    await db.commit()

    return {"id": str(batch.id), "status": bill.status, "energy_bill_id": str(bill.id),
            "bill": _bill_to_dict(bill, line_items)}


@router.get("/energy-bills")
async def list_energy_bills(
    status: str | None = None,
    session: dict = Depends(require_permission("bills.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(EnergyBill).where(EnergyBill.organization_id == organization_id)
    if status is not None:
        query = query.where(EnergyBill.status == status)
    rows = (await db.execute(query)).scalars().all()
    return [_bill_to_dict(b, await _load_line_items(db, b.id)) for b in rows]


async def _load_line_items(db: AsyncSession, bill_id: uuid.UUID) -> list[BillLineItem]:
    return (await db.execute(
        select(BillLineItem).where(BillLineItem.energy_bill_id == bill_id)
    )).scalars().all()


@router.get("/energy-bills/{bill_id}")
async def get_energy_bill(
    bill_id: uuid.UUID,
    session: dict = Depends(require_permission("bills.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    bill = (await db.execute(
        select(EnergyBill).where(EnergyBill.id == bill_id, EnergyBill.organization_id == organization_id)
    )).scalar_one_or_none()
    if bill is None:
        raise HTTPException(status_code=404, detail="energy bill not found")
    line_items = await _load_line_items(db, bill.id)
    return _bill_to_dict(bill, line_items)


class EnergyBillUpdateRequest(BaseModel):
    reference_month: datetime.date | None = None
    issue_date: datetime.date | None = None
    due_date: datetime.date | None = None
    total_amount: float | None = None
    total_consumption: float | None = None
    unit: str | None = None
    declared_tariff_modality: str | None = None
    tariff_id: uuid.UUID | None = None


@router.patch("/energy-bills/{bill_id}")
async def update_energy_bill(
    bill_id: uuid.UUID,
    payload: EnergyBillUpdateRequest,
    session: dict = Depends(require_permission("bills.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    bill = (await db.execute(
        select(EnergyBill).where(EnergyBill.id == bill_id, EnergyBill.organization_id == organization_id)
    )).scalar_one_or_none()
    if bill is None:
        raise HTTPException(status_code=404, detail="energy bill not found")

    updates = payload.model_dump(exclude_unset=True)
    field_confidence = dict(bill.field_confidence or {})
    for field_name, value in updates.items():
        setattr(bill, field_name, value)
        field_confidence[field_name] = 1.0  # a human-provided value is fully trusted
    bill.field_confidence = field_confidence  # full reassignment: JSONB mutation is not tracked in-place

    # Load line items before commit: `get_db_for_session` wraps the request in an explicit
    # `session.begin()` context, and executing a new query after an explicit `db.commit()`
    # inside that context raises `InvalidRequestError` ("closed transaction inside context
    # manager"). Line items are unaffected by this update, so loading them first is safe.
    line_items = await _load_line_items(db, bill.id)
    await db.commit()
    return _bill_to_dict(bill, line_items)


@router.post("/energy-bills/{bill_id}/confirm")
async def confirm_energy_bill(
    bill_id: uuid.UUID,
    session: dict = Depends(require_permission("bills.audit")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    bill = (await db.execute(
        select(EnergyBill).where(EnergyBill.id == bill_id, EnergyBill.organization_id == organization_id)
    )).scalar_one_or_none()
    if bill is None:
        raise HTTPException(status_code=404, detail="energy bill not found")
    if bill.status not in ("imported", "under_review"):
        raise HTTPException(status_code=409, detail=f"cannot confirm a bill in status {bill.status!r}")

    low_confidence = sorted(
        f for f, c in (bill.field_confidence or {}).items()
        if c < settings.bill_review_confidence_threshold
    )
    if low_confidence:
        raise HTTPException(
            status_code=409,
            detail=f"low confidence fields pending manual review: {', '.join(low_confidence)}",
        )

    bill.status = "audited"
    bill.confirmed_by_user_id = uuid.UUID(session["user_id"])
    bill.confirmed_at = datetime.datetime.now(timezone.utc)
    # Load line items before commit: see the comment in `update_energy_bill` above.
    line_items = await _load_line_items(db, bill.id)
    await db.commit()
    return _bill_to_dict(bill, line_items)


@router.get("/energy-bills/{bill_id}/comparison")
async def get_energy_bill_comparison(
    bill_id: uuid.UUID,
    session: dict = Depends(require_permission("bills.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    bill = (await db.execute(
        select(EnergyBill).where(EnergyBill.id == bill_id, EnergyBill.organization_id == organization_id)
    )).scalar_one_or_none()
    if bill is None:
        raise HTTPException(status_code=404, detail="energy bill not found")

    line_items = await _load_line_items(db, bill.id)

    effective_tariff = None
    if bill.tariff_id is not None:
        effective_tariff = (await db.execute(
            select(Tariff).where(Tariff.id == bill.tariff_id)
        )).scalar_one_or_none()

    utility_account = (await db.execute(
        select(UtilityAccountForComparison).where(UtilityAccountForComparison.id == bill.utility_account_id)
    )).scalar_one_or_none()
    authorized_demand_kw = None
    if utility_account is not None:
        site = (await db.execute(
            select(Site).where(Site.id == utility_account.site_id)
        )).scalar_one_or_none()
        if site is not None:
            authorized_demand_kw = site.authorized_demand_kw

    previous_bills = (await db.execute(
        select(EnergyBill).where(
            EnergyBill.utility_account_id == bill.utility_account_id,
            EnergyBill.id != bill.id,
            EnergyBill.reference_month < bill.reference_month,
        ).order_by(EnergyBill.reference_month.desc()).limit(12)
    )).scalars().all()

    result = compare_bill(bill, line_items, effective_tariff, authorized_demand_kw, previous_bills)
    return {
        "bill_id": str(bill.id),
        "inconsistencies": [{"rule": i.rule, "message": i.message} for i in result.inconsistencies],
        "previous_bills": [
            {"id": p.id, "reference_month": p.reference_month, "total_amount": p.total_amount,
             "total_consumption": p.total_consumption}
            for p in result.previous_bills
        ],
    }


from app.models.audit_log import AuditLog


@router.get("/energy-bills/{bill_id}/audit-history")
async def get_energy_bill_audit_history(
    bill_id: uuid.UUID,
    session: dict = Depends(require_permission("bills.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    bill = (await db.execute(
        select(EnergyBill).where(EnergyBill.id == bill_id, EnergyBill.organization_id == organization_id)
    )).scalar_one_or_none()
    if bill is None:
        raise HTTPException(status_code=404, detail="energy bill not found")

    rows = (await db.execute(
        select(AuditLog).where(AuditLog.entity_type == "energy_bills", AuditLog.entity_id == bill_id)
        .order_by(AuditLog.created_at.asc())
    )).scalars().all()
    return [
        {"id": str(r.id), "action": r.action, "user_id": str(r.user_id) if r.user_id else None,
         "before": r.before, "after": r.after, "created_at": r.created_at.isoformat()}
        for r in rows
    ]
