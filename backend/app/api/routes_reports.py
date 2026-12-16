import uuid
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.action_plan import ActionPlan
from app.models.anomaly import Anomaly
from app.models.audit_log import AuditLog
from app.models.energy_bill import EnergyBill
from app.models.recommendation import Recommendation
from app.models.savings_measurement import SavingsMeasurement
from app.models.site import Site
from app.models.utility_account import UtilityAccount
from app.reporting.report_builder import build_executive_report_lines, build_technical_report_lines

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
