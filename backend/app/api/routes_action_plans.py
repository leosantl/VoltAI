import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from dateutil.relativedelta import relativedelta
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.analytics.action_plan_lifecycle import is_legal_transition
from app.analytics.intervention_comparison import compare_before_after
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.action_plan import ActionPlan
from app.models.energy_bill import EnergyBill
from app.models.recommendation import Recommendation
from app.models.utility_account import UtilityAccount

_COMPARISON_WINDOW_MONTHS = 3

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
    await db.commit()
    return _action_plan_to_dict(plan)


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
