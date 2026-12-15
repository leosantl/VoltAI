from datetime import datetime, timezone
from decimal import Decimal
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.analytics.savings_calculation import compute_savings, is_eligible_for_verification
from app.db import tenant_scoped_session
from app.models.action_plan import ActionPlan
from app.models.energy_bill import EnergyBill
from app.models.recommendation import Recommendation
from app.models.savings_measurement import SavingsMeasurement
from app.models.utility_account import UtilityAccount


async def fetch_audited_bill_consumptions(
    db: AsyncSession, organization_id, site_id, start, end,
) -> list[Decimal]:
    """Public (no leading underscore): reused directly by `routes_action_plans.py`'s auto-
    baseline hook (Task 17) and `routes_measurements.py` (Tasks 18, 22) for exactly the same
    audited-only discipline `routes_dashboard.py`/Fase 7's `audited_monthly_history` and Fase 8's
    `routes_action_plans.py::_audited_consumption_sum` already established -- the raw per-bill
    values are returned (not pre-summed in SQL) so the pure `compute_baseline_consumption`/
    `compute_savings` functions do the actual arithmetic, kept independently testable."""
    rows = (await db.execute(
        select(EnergyBill.total_consumption)
        .join(UtilityAccount, UtilityAccount.id == EnergyBill.utility_account_id)
        .where(
            UtilityAccount.site_id == site_id, EnergyBill.organization_id == organization_id,
            EnergyBill.status == "audited",
            EnergyBill.reference_month >= start, EnergyBill.reference_month < end,
        )
    )).scalars().all()
    return [Decimal(v) for v in rows]


async def verify_eligible_savings_measurements_for_organization(organization_id: str) -> int:
    """M6-3/ADR-0019: for every `savings_measurements` row still `savings_type == "estimated"`
    whose action plan has been `completed` for at least `VERIFICATION_ELIGIBILITY_DAYS`, re-sums
    the row's own already-fixed `[period_start, period_end)` window from audited `energy_bills`
    and updates the row IN PLACE to `savings_type == "verified"`. Idempotent by construction
    (mirrors Fase 8's overdue-job precedent): once a row's `savings_type` flips inside this run,
    it no longer matches this function's own query on a later run. Returns the number of rows
    verified in this run."""
    now = datetime.now(timezone.utc)
    verified = 0
    async for session in tenant_scoped_session(organization_id):
        rows = (await session.execute(
            select(SavingsMeasurement, ActionPlan)
            .join(ActionPlan, ActionPlan.id == SavingsMeasurement.action_plan_id)
            .where(
                SavingsMeasurement.organization_id == organization_id,
                SavingsMeasurement.savings_type == "estimated",
                ActionPlan.completed_at.is_not(None),
            )
        )).all()
        for measurement, plan in rows:
            if not is_eligible_for_verification(plan.completed_at, now):
                continue
            recommendation = (await session.execute(
                select(Recommendation).where(Recommendation.id == plan.recommendation_id)
            )).scalar_one()

            bill_values = await fetch_audited_bill_consumptions(
                session, organization_id, recommendation.site_id,
                measurement.period_start, measurement.period_end)
            actual_consumption = sum(bill_values, Decimal("0"))
            reference = (
                measurement.adjusted_baseline_consumption
                if measurement.adjusted_baseline_consumption is not None
                else measurement.baseline_consumption
            )
            measurement.actual_consumption = actual_consumption
            measurement.verified_savings = compute_savings(reference, actual_consumption)
            measurement.savings_type = "verified"
            verified += 1
        await session.commit()
    return verified
