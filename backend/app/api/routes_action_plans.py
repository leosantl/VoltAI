import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.analytics.action_plan_lifecycle import is_legal_transition
from app.analytics.adjustment_factors import ADJUSTED_LABEL, NOT_ADJUSTED_LABEL, apply_adjustment_factors
from app.analytics.baseline_calculation import (
    BASELINE_WINDOW_MONTHS, DEFAULT_BASELINE_METHOD, compute_baseline_consumption,
)
from app.analytics.intervention_comparison import compare_before_after
from app.analytics.savings_calculation import compute_savings
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.jobs.savings_verification import fetch_audited_bill_consumptions
from app.models.action_plan import ActionPlan
from app.models.baseline import Baseline
from app.models.energy_bill import EnergyBill
from app.models.recommendation import Recommendation
from app.models.savings_measurement import SavingsMeasurement
from app.models.utility_account import UtilityAccount

_COMPARISON_WINDOW_MONTHS = 3
_MEASUREMENT_WINDOW_MONTHS = 3  # mirrors BASELINE_WINDOW_MONTHS/ADR-0016's own 3-month window

router = APIRouter(tags=["action_plans"])


def _action_plan_to_dict(p: ActionPlan) -> dict:
    return {
        "id": str(p.id), "organization_id": str(p.organization_id),
        "recommendation_id": str(p.recommendation_id), "title": p.title,
        "owner_user_id": str(p.owner_user_id), "due_date": p.due_date.isoformat(),
        "status": p.status,
        "started_at": p.started_at.isoformat() if p.started_at else None,
        "completed_at": p.completed_at.isoformat() if p.completed_at else None,
        "has_intervention_comparison": p.status == "completed",
    }


async def _get_action_plan_or_404(
    db: AsyncSession, organization_id: uuid.UUID, action_plan_id: uuid.UUID,
) -> ActionPlan:
    plan = (await db.execute(
        select(ActionPlan).where(
            ActionPlan.id == action_plan_id, ActionPlan.organization_id == organization_id)
    )).scalar_one_or_none()
    if plan is None:
        raise HTTPException(status_code=404, detail="action plan not found")
    return plan


def _baseline_to_dict(b: Baseline) -> dict:
    return {
        "id": str(b.id), "organization_id": str(b.organization_id), "site_id": str(b.site_id),
        "action_plan_id": str(b.action_plan_id), "method": b.method,
        "period_start": b.period_start.isoformat(), "period_end": b.period_end.isoformat(),
        "baseline_consumption": str(b.baseline_consumption), "unit": b.unit,
        "computed_at": b.computed_at.isoformat(), "created_at": b.created_at.isoformat(),
    }


async def _auto_create_baseline(
    db: AsyncSession, organization_id: uuid.UUID, site_id: uuid.UUID, action_plan_id: uuid.UUID,
) -> Baseline | None:
    """Jornada 4 step 2: 'sistema registra baseline automaticamente a partir do histórico do
    site' -- best-effort only (Assumption 6): a site with zero audited bills in the window gets
    no baseline row at all here, and the plan's own creation still succeeds."""
    period_end = date.today()
    period_start = period_end - relativedelta(months=BASELINE_WINDOW_MONTHS)
    bill_values = await fetch_audited_bill_consumptions(
        db, organization_id, site_id, period_start, period_end)
    baseline_consumption = compute_baseline_consumption(bill_values)
    if baseline_consumption is None:
        return None
    baseline = Baseline(
        organization_id=organization_id, site_id=site_id, action_plan_id=action_plan_id,
        method=DEFAULT_BASELINE_METHOD, period_start=period_start, period_end=period_end,
        baseline_consumption=baseline_consumption,
    )
    db.add(baseline)
    return baseline


class CreateActionPlanRequest(BaseModel):
    recommendation_id: uuid.UUID
    title: str
    owner_user_id: uuid.UUID
    due_date: date

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("title must not be blank")
        return v

    @field_validator("due_date")
    @classmethod
    def due_date_must_not_be_in_the_past(cls, v: date) -> date:
        if v < date.today():
            raise ValueError("due_date must not be in the past")
        return v


@router.post("/action-plans", status_code=status.HTTP_201_CREATED)
async def create_action_plan(
    payload: CreateActionPlanRequest,
    session: dict = Depends(require_permission("action_plans.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    recommendation = (await db.execute(
        select(Recommendation).where(
            Recommendation.id == payload.recommendation_id,
            Recommendation.organization_id == organization_id)
    )).scalar_one_or_none()
    if recommendation is None:
        raise HTTPException(status_code=404, detail="recommendation not found")
    if recommendation.status != "approved":
        raise HTTPException(
            status_code=409,
            detail=f"recommendation must be 'approved' before an action plan can be created "
                   f"(current status: {recommendation.status!r})",
        )

    plan = ActionPlan(
        organization_id=organization_id, recommendation_id=recommendation.id,
        title=payload.title, owner_user_id=payload.owner_user_id, due_date=payload.due_date,
        status="planned",
    )
    db.add(plan)
    recommendation.status = "in_progress"
    await db.flush()  # assigns plan.id before the baseline FK needs it

    try:
        baseline = await _auto_create_baseline(
            db, organization_id, recommendation.site_id, plan.id)
    except Exception:
        # Best-effort only (Jornada 4 step 2): an unexpected failure while auto-computing the
        # baseline must never block the action plan's own creation.
        baseline = None
    await db.commit()

    body = _action_plan_to_dict(plan)
    body["baseline"] = _baseline_to_dict(baseline) if baseline is not None else None
    return body


@router.get("/action-plans")
async def list_action_plans(
    status_filter: str | None = Query(default=None, alias="status"),
    recommendation_id: uuid.UUID | None = None,
    session: dict = Depends(require_permission("action_plans.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(ActionPlan).where(ActionPlan.organization_id == organization_id)
    if status_filter is not None:
        query = query.where(ActionPlan.status == status_filter)
    if recommendation_id is not None:
        query = query.where(ActionPlan.recommendation_id == recommendation_id)
    rows = (await db.execute(query.order_by(ActionPlan.due_date))).scalars().all()
    if not rows:
        return {"is_empty": True, "action_plans": []}
    return {"is_empty": False, "action_plans": [_action_plan_to_dict(p) for p in rows]}


async def _audited_consumption_sum(
    db: AsyncSession, organization_id: uuid.UUID, site_id: uuid.UUID,
    start, end,
) -> Decimal:
    total = (await db.execute(
        select(func.coalesce(func.sum(EnergyBill.total_consumption), Decimal("0")))
        .join(UtilityAccount, UtilityAccount.id == EnergyBill.utility_account_id)
        .where(
            UtilityAccount.site_id == site_id, EnergyBill.organization_id == organization_id,
            EnergyBill.status == "audited",
            EnergyBill.reference_month >= start, EnergyBill.reference_month < end,
        )
    )).scalar_one()
    return Decimal(total)


async def _intervention_comparison_or_none(
    db: AsyncSession, organization_id: uuid.UUID, plan: ActionPlan,
) -> dict | None:
    if plan.status != "completed" or plan.started_at is None or plan.completed_at is None:
        return None
    recommendation = (await db.execute(
        select(Recommendation).where(Recommendation.id == plan.recommendation_id)
    )).scalar_one()

    baseline_end = plan.started_at.date().replace(day=1)
    baseline_start = baseline_end - relativedelta(months=_COMPARISON_WINDOW_MONTHS)
    post_start = plan.completed_at.date().replace(day=1)
    post_end = post_start + relativedelta(months=_COMPARISON_WINDOW_MONTHS)

    baseline_kwh = await _audited_consumption_sum(
        db, organization_id, recommendation.site_id, baseline_start, baseline_end)
    post_kwh = await _audited_consumption_sum(
        db, organization_id, recommendation.site_id, post_start, post_end)
    if baseline_kwh == 0 and post_kwh == 0:
        return None

    comparison = compare_before_after(baseline_kwh, post_kwh)
    return {
        "baseline_consumption_kwh": str(comparison.baseline_consumption_kwh),
        "post_consumption_kwh": str(comparison.post_consumption_kwh),
        "change_pct": str(comparison.change_pct) if comparison.change_pct is not None else None,
        "label": comparison.label,
    }


@router.get("/action-plans/{action_plan_id}")
async def get_action_plan(
    action_plan_id: uuid.UUID,
    session: dict = Depends(require_permission("action_plans.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    plan = await _get_action_plan_or_404(db, organization_id, action_plan_id)
    body = _action_plan_to_dict(plan)
    body["intervention_comparison"] = await _intervention_comparison_or_none(db, organization_id, plan)
    return body


@router.post("/action-plans/{action_plan_id}/start")
async def start_action_plan(
    action_plan_id: uuid.UUID,
    session: dict = Depends(require_permission("action_plans.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    plan = await _get_action_plan_or_404(db, organization_id, action_plan_id)
    if not is_legal_transition(plan.status, "in_progress"):
        raise HTTPException(status_code=409,
                             detail=f"cannot start a plan in status {plan.status!r}")
    plan.status = "in_progress"
    if plan.started_at is None:
        plan.started_at = datetime.now(timezone.utc)
    await db.commit()
    return _action_plan_to_dict(plan)


@router.post("/action-plans/{action_plan_id}/complete")
async def complete_action_plan(
    action_plan_id: uuid.UUID,
    session: dict = Depends(require_permission("action_plans.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    plan = await _get_action_plan_or_404(db, organization_id, action_plan_id)
    if not is_legal_transition(plan.status, "completed"):
        raise HTTPException(status_code=409,
                             detail=f"cannot complete a plan in status {plan.status!r}")
    plan.status = "completed"
    plan.completed_at = datetime.now(timezone.utc)

    recommendation = (await db.execute(
        select(Recommendation).where(Recommendation.id == plan.recommendation_id)
    )).scalar_one()
    recommendation.status = "done"
    await db.commit()
    return _action_plan_to_dict(plan)


@router.post("/action-plans/{action_plan_id}/cancel")
async def cancel_action_plan(
    action_plan_id: uuid.UUID,
    session: dict = Depends(require_permission("action_plans.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    plan = await _get_action_plan_or_404(db, organization_id, action_plan_id)
    if not is_legal_transition(plan.status, "cancelled"):
        raise HTTPException(status_code=409,
                             detail=f"cannot cancel a plan in status {plan.status!r}")
    plan.status = "cancelled"

    recommendation = (await db.execute(
        select(Recommendation).where(Recommendation.id == plan.recommendation_id)
    )).scalar_one()
    recommendation.status = "approved"  # revert so it can be replanned
    await db.commit()
    return _action_plan_to_dict(plan)


async def _site_id_for_action_plan(db: AsyncSession, plan: ActionPlan) -> uuid.UUID:
    recommendation = (await db.execute(
        select(Recommendation).where(Recommendation.id == plan.recommendation_id)
    )).scalar_one()
    return recommendation.site_id


@router.post("/action-plans/{action_plan_id}/baselines", status_code=status.HTTP_201_CREATED)
async def create_baseline(
    action_plan_id: uuid.UUID,
    session: dict = Depends(require_permission("measurements.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    """M6-1 manual recompute: always an INSERT of a new version row (baselines is append-only --
    see app/models/baseline.py), never an UPDATE of an existing one."""
    organization_id = uuid.UUID(session["organization_id"])
    plan = await _get_action_plan_or_404(db, organization_id, action_plan_id)
    site_id = await _site_id_for_action_plan(db, plan)

    period_end = date.today()
    period_start = period_end - relativedelta(months=BASELINE_WINDOW_MONTHS)
    bill_values = await fetch_audited_bill_consumptions(
        db, organization_id, site_id, period_start, period_end)
    baseline_consumption = compute_baseline_consumption(bill_values)
    if baseline_consumption is None:
        raise HTTPException(
            status_code=409,
            detail="no audited energy_bills found for this site in the baseline window "
                   f"({period_start.isoformat()} to {period_end.isoformat()})",
        )

    baseline = Baseline(
        organization_id=organization_id, site_id=site_id, action_plan_id=plan.id,
        method=DEFAULT_BASELINE_METHOD, period_start=period_start, period_end=period_end,
        baseline_consumption=baseline_consumption,
    )
    db.add(baseline)
    await db.commit()
    return _baseline_to_dict(baseline)


@router.get("/action-plans/{action_plan_id}/baselines")
async def list_baselines(
    action_plan_id: uuid.UUID,
    session: dict = Depends(require_permission("measurements.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    """Baselines is append-only, so 'history' here means every version row ever inserted for
    this action plan, newest first -- never a single mutated row."""
    organization_id = uuid.UUID(session["organization_id"])
    await _get_action_plan_or_404(db, organization_id, action_plan_id)  # 404s cross-org/unknown
    rows = (await db.execute(
        select(Baseline)
        .where(Baseline.organization_id == organization_id, Baseline.action_plan_id == action_plan_id)
        .order_by(Baseline.created_at.desc())
    )).scalars().all()
    if not rows:
        return {"is_empty": True, "baselines": []}
    return {"is_empty": False, "baselines": [_baseline_to_dict(b) for b in rows]}


def _savings_measurement_to_dict(m: SavingsMeasurement) -> dict:
    return {
        "id": str(m.id), "organization_id": str(m.organization_id),
        "action_plan_id": str(m.action_plan_id), "baseline_id": str(m.baseline_id),
        "method": m.method, "period_start": m.period_start.isoformat(),
        "period_end": m.period_end.isoformat(),
        "baseline_consumption": str(m.baseline_consumption),
        "adjusted_baseline_consumption": (
            str(m.adjusted_baseline_consumption) if m.adjusted_baseline_consumption is not None
            else None
        ),
        "adjustment_label": (
            NOT_ADJUSTED_LABEL if m.adjusted_baseline_consumption is None else ADJUSTED_LABEL
        ),
        "actual_consumption": str(m.actual_consumption),
        "estimated_savings": str(m.estimated_savings),
        "verified_savings": str(m.verified_savings) if m.verified_savings is not None else None,
        "savings_type": m.savings_type, "adjustment_factors": m.adjustment_factors,
        "evidence_file_ids": [str(f) for f in m.evidence_file_ids],
        "created_at": m.created_at.isoformat(), "updated_at": m.updated_at.isoformat(),
    }


class AdjustmentFactorsInput(BaseModel):
    source: str
    factors: dict[str, Decimal]

    @field_validator("source")
    @classmethod
    def source_must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("source must not be blank")
        return v

    @field_validator("factors")
    @classmethod
    def factors_must_be_recognized_and_non_empty(cls, v: dict) -> dict:
        from app.analytics.adjustment_factors import RECOGNIZED_FACTOR_KEYS
        if not v:
            raise ValueError("factors must have at least one entry when provided")
        unknown = set(v) - set(RECOGNIZED_FACTOR_KEYS)
        if unknown:
            raise ValueError(f"unknown adjustment factor key(s): {sorted(unknown)}")
        return v


class CreateSavingsMeasurementRequest(BaseModel):
    adjustment_factors: AdjustmentFactorsInput | None = None
    evidence_file_ids: list[uuid.UUID] = []


@router.post("/action-plans/{action_plan_id}/savings-measurements",
             status_code=status.HTTP_201_CREATED)
async def create_savings_measurement(
    action_plan_id: uuid.UUID,
    payload: CreateSavingsMeasurementRequest,
    session: dict = Depends(require_permission("measurements.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    """M6-3: creates the `estimated` savings_measurements row for a completed action plan. The
    periodic verification job (separate task) later updates this same row in place to
    `verified` -- this table is NOT append-only, unlike baselines."""
    organization_id = uuid.UUID(session["organization_id"])
    plan = await _get_action_plan_or_404(db, organization_id, action_plan_id)
    if plan.status != "completed":
        raise HTTPException(
            status_code=409,
            detail=f"action plan must be 'completed' before a savings measurement can be "
                   f"registered (current status: {plan.status!r})",
        )

    baseline = (await db.execute(
        select(Baseline)
        .where(Baseline.organization_id == organization_id, Baseline.action_plan_id == plan.id)
        .order_by(Baseline.created_at.desc())
    )).scalars().first()
    if baseline is None:
        raise HTTPException(
            status_code=409,
            detail="no baseline registered for this action plan -- register one first via "
                   "POST /action-plans/{id}/baselines",
        )

    period_start = plan.completed_at.date().replace(day=1)
    period_end = period_start + relativedelta(months=_MEASUREMENT_WINDOW_MONTHS)
    site_id = await _site_id_for_action_plan(db, plan)
    bill_values = await fetch_audited_bill_consumptions(
        db, organization_id, site_id, period_start, period_end)
    if not bill_values:
        raise HTTPException(
            status_code=409,
            detail="no audited energy_bills found yet in the post-intervention window "
                   f"({period_start.isoformat()} to {period_end.isoformat()})",
        )
    actual_consumption = sum(bill_values, Decimal("0"))

    adjustment_factors_dict = (
        {"source": payload.adjustment_factors.source,
         "factors": {k: str(v) for k, v in payload.adjustment_factors.factors.items()}}
        if payload.adjustment_factors is not None else None
    )
    adjustment = apply_adjustment_factors(baseline.baseline_consumption, adjustment_factors_dict)
    reference = (
        adjustment.adjusted_baseline_consumption
        if adjustment.adjusted_baseline_consumption is not None
        else baseline.baseline_consumption
    )
    estimated_savings = compute_savings(reference, actual_consumption)

    measurement = SavingsMeasurement(
        organization_id=organization_id, action_plan_id=plan.id, baseline_id=baseline.id,
        method=baseline.method, period_start=period_start, period_end=period_end,
        baseline_consumption=baseline.baseline_consumption,
        adjusted_baseline_consumption=adjustment.adjusted_baseline_consumption,
        actual_consumption=actual_consumption, estimated_savings=estimated_savings,
        verified_savings=None, savings_type="estimated",
        adjustment_factors=adjustment_factors_dict or {},
        evidence_file_ids=payload.evidence_file_ids,
    )
    db.add(measurement)
    await db.commit()
    return _savings_measurement_to_dict(measurement)


@router.get("/action-plans/{action_plan_id}/savings-measurements")
async def list_savings_measurements(
    action_plan_id: uuid.UUID,
    session: dict = Depends(require_permission("measurements.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    await _get_action_plan_or_404(db, organization_id, action_plan_id)
    rows = (await db.execute(
        select(SavingsMeasurement)
        .where(SavingsMeasurement.organization_id == organization_id,
               SavingsMeasurement.action_plan_id == action_plan_id)
        .order_by(SavingsMeasurement.created_at.desc())
    )).scalars().all()
    if not rows:
        return {"is_empty": True, "savings_measurements": []}
    return {"is_empty": False,
            "savings_measurements": [_savings_measurement_to_dict(m) for m in rows]}


@router.get("/action-plans/{action_plan_id}/measurement")
async def get_measurement(
    action_plan_id: uuid.UUID,
    session: dict = Depends(require_permission("measurements.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    """Tela 19's single combined read: the latest baseline and the latest savings_measurement
    for this action plan, side by side -- never merged into one number (M6-3's own acceptance
    criterion). Independent of, and never overwritten by, this router's own `GET
    /action-plans/{id}` `intervention_comparison` field."""
    organization_id = uuid.UUID(session["organization_id"])
    await _get_action_plan_or_404(db, organization_id, action_plan_id)

    baseline = (await db.execute(
        select(Baseline)
        .where(Baseline.organization_id == organization_id, Baseline.action_plan_id == action_plan_id)
        .order_by(Baseline.created_at.desc())
    )).scalars().first()
    measurement = (await db.execute(
        select(SavingsMeasurement)
        .where(SavingsMeasurement.organization_id == organization_id,
               SavingsMeasurement.action_plan_id == action_plan_id)
        .order_by(SavingsMeasurement.created_at.desc())
    )).scalars().first()

    return {
        "action_plan_id": str(action_plan_id),
        "baseline": _baseline_to_dict(baseline) if baseline is not None else None,
        "savings_measurement": (
            _savings_measurement_to_dict(measurement) if measurement is not None else None
        ),
    }
