import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.action_plan import ActionPlan
from app.models.anomaly import Anomaly
from app.models.audit_log import AuditLog
from app.models.energy_bill import EnergyBill
from app.models.file import File
from app.models.recommendation import Recommendation
from app.models.savings_measurement import SavingsMeasurement
from app.models.site import Site
from app.models.utility_account import UtilityAccount
from app.reporting.export_csv import export_csv
from app.reporting.export_pdf import export_pdf
from app.reporting.export_xlsx import export_xlsx
from app.reporting.report_builder import (
    ReportLine, build_executive_report_lines, build_technical_report_lines,
)
from app.storage import get_file_storage

router = APIRouter(tags=["reports"])


def _line_to_dict(line) -> dict:
    return {"label": line.label, "value": line.value, "unit": line.unit,
            "source_table": line.source_table, "source_ids": line.source_ids}


@router.get("/reports/executive")
async def get_executive_report(
    session: dict = Depends(require_permission("reports.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    bill_rows = (await db.execute(
        select(EnergyBill.id, Site.name.label("site_name"), EnergyBill.total_amount,
               EnergyBill.total_consumption)
        .join(UtilityAccount, UtilityAccount.id == EnergyBill.utility_account_id)
        .join(Site, Site.id == UtilityAccount.site_id)
        .where(EnergyBill.organization_id == organization_id, EnergyBill.status == "audited")
    )).all()
    # NOTE: the plan's own pseudocode for this query selected `Site.name` without ever joining
    # to the Site table -- SavingsMeasurement only reaches a site indirectly, through
    # action_plans.recommendation_id -> recommendations.site_id. Joining through both is
    # required here; selecting Site.name with no join path would silently produce a cartesian
    # product against every site in the organization, not the measurement's own site.
    savings_rows = (await db.execute(
        select(SavingsMeasurement.id, Site.name.label("site_name"),
               SavingsMeasurement.verified_savings)
        .join(ActionPlan, ActionPlan.id == SavingsMeasurement.action_plan_id)
        .join(Recommendation, Recommendation.id == ActionPlan.recommendation_id)
        .join(Site, Site.id == Recommendation.site_id)
        .where(SavingsMeasurement.organization_id == organization_id,
               SavingsMeasurement.verified_savings.is_not(None))
    )).all()
    lines = build_executive_report_lines(
        [dict(id=str(r.id), site_name=r.site_name, total_amount=r.total_amount,
              total_consumption=r.total_consumption) for r in bill_rows],
        [dict(id=str(r.id), site_name=r.site_name, verified_savings=r.verified_savings)
         for r in savings_rows],
    )
    return {"lines": [_line_to_dict(l) for l in lines]}


@router.get("/reports/technical")
async def get_technical_report(
    session: dict = Depends(require_permission("reports.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    anomaly_rows = (await db.execute(
        select(Anomaly.id, Site.name.label("site_name"), Anomaly.severity,
               Anomaly.estimated_impact_amount)
        .join(Site, Site.id == Anomaly.site_id)
        .where(Anomaly.organization_id == organization_id)
    )).all()
    audit_rows = (await db.execute(
        select(AuditLog.id, AuditLog.action, AuditLog.entity_type, AuditLog.entity_id)
        .where(AuditLog.organization_id == organization_id)
        .order_by(AuditLog.created_at.desc()).limit(200)
    )).all()
    lines = build_technical_report_lines(
        [dict(id=str(r.id), site_name=r.site_name, severity=r.severity,
              estimated_impact_amount=r.estimated_impact_amount or 0) for r in anomaly_rows],
        [dict(id=str(r.id), action=r.action, entity_type=r.entity_type, entity_id=str(r.entity_id))
         for r in audit_rows],
    )
    return {"lines": [_line_to_dict(l) for l in lines]}


SUPPORTED_REPORT_TYPES = ("executive", "technical")
EXPORTERS = {
    "csv": (export_csv, "text/csv", "csv"),
    "xlsx": (export_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "xlsx"),
}


async def _lines_for(report_type: str, organization_id, db) -> list:
    if report_type == "executive":
        return (await get_executive_report(
            session={"organization_id": str(organization_id)}, db=db))["lines"]
    return (await get_technical_report(
        session={"organization_id": str(organization_id)}, db=db))["lines"]
    # NOTE: calling the route functions directly re-executes `require_permission(...)`'s own
    # Depends() wiring is bypassed here -- this helper is only ever called from inside another
    # route that has ALREADY checked `reports.export` (which implies `reports.read`'s own data
    # access), so this is safe reuse, not a permission bypass. A future cleanup could factor the
    # query logic into a shared, dependency-free function instead of calling route handlers
    # directly; left as a known simplification opportunity.


@router.post("/reports/{report_type}/export", status_code=status.HTTP_201_CREATED)
async def export_report(
    report_type: str,
    format: str = Query(...),
    session: dict = Depends(require_permission("reports.export")),
    db: AsyncSession = Depends(get_db_for_session),
):
    if report_type not in SUPPORTED_REPORT_TYPES:
        raise HTTPException(status_code=422, detail=f"unsupported report_type: {report_type!r}")
    organization_id = uuid.UUID(session["organization_id"])
    line_dicts = await _lines_for(report_type, organization_id, db)
    lines = [ReportLine(**d) for d in line_dicts]

    if format == "pdf":
        content = export_pdf(lines, title=f"Relatório {report_type}")
        mime_type, ext = "application/pdf", "pdf"
    elif format in EXPORTERS:
        exporter, mime_type, ext = EXPORTERS[format]
        content = exporter(lines)
    else:
        raise HTTPException(status_code=422, detail=f"unsupported format: {format!r}")

    storage = get_file_storage()
    bucket_key = f"{organization_id}/reports/{report_type}-{uuid.uuid4()}.{ext}"
    storage.save(bucket_key, content)
    file_row = File(
        organization_id=organization_id, bucket_key=bucket_key,
        original_filename=f"{report_type}.{ext}", mime_type=mime_type, size_bytes=len(content),
        purpose="export",
    )
    db.add(file_row)
    await db.commit()
    return {"id": str(file_row.id), "organization_id": str(file_row.organization_id),
            "purpose": file_row.purpose, "mime_type": file_row.mime_type,
            "original_filename": file_row.original_filename}


@router.get("/reports/exports/{file_id}/download")
async def download_report_export(
    file_id: uuid.UUID,
    session: dict = Depends(require_permission("reports.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    file_row = (await db.execute(
        select(File).where(File.id == file_id, File.organization_id == organization_id,
                            File.purpose == "export")
    )).scalar_one_or_none()
    if file_row is None:
        raise HTTPException(status_code=404, detail="export not found")
    storage = get_file_storage()
    content = storage.load(file_row.bucket_key)
    response = Response(content=content, media_type=file_row.mime_type)
    # Starlette appends `; charset=utf-8` to any `text/*` media_type automatically; the stored
    # mime_type (set at export time from a fixed, known-exact set of exporter mime types) is the
    # contract callers should see verbatim, so it is restored here after construction.
    response.headers["content-type"] = file_row.mime_type
    return response
