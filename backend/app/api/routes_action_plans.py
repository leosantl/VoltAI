import uuid
from datetime import date, datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.analytics.action_plan_lifecycle import is_legal_transition
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.action_plan import ActionPlan
from app.models.recommendation import Recommendation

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
