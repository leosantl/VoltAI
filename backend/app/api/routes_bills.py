import uuid
from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile, File as FastAPIFile, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.billing.bill_template_parser import BillParseError, parse_energy_bill_csv
from app.db import get_db_for_session
from app.models.data_source import DataSource
from app.models.file import File
from app.models.ingestion_batch import IngestionBatch
from app.models.utility_account import UtilityAccount
from app.storage import get_file_storage

router = APIRouter(tags=["bills"])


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
        parse_energy_bill_csv(content)
    except BillParseError as exc:
        batch.status = "failed"
        batch.error_summary = str(exc)
        batch.row_count = 0
        batch.error_count = 1
        await db.commit()
        return {"id": str(batch.id), "status": batch.status, "error_summary": batch.error_summary,
                "energy_bill_id": None}

    batch.status = "succeeded"
    await db.commit()
    return {"id": str(batch.id), "status": batch.status, "energy_bill_id": None}
