import uuid
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.analytics.efficiency_scoring import compute_priority_score
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.anomaly import Anomaly
from app.models.recommendation import Recommendation
from app.models.site import Site


router = APIRouter(tags=["recommendations"])


def _recommendation_to_dict(r: Recommendation) -> dict:
    return {
        "id": str(r.id), "organization_id": str(r.organization_id), "site_id": str(r.site_id),
        "anomaly_id": str(r.anomaly_id) if r.anomaly_id else None,
        "title": r.title, "description": r.description,
        "estimated_savings_amount": str(r.estimated_savings_amount),
        "estimated_savings_kwh": (
            str(r.estimated_savings_kwh) if r.estimated_savings_kwh is not None else None
        ),
        "confidence": str(r.confidence), "priority_score": str(r.priority_score),
        "status": r.status,
        "owner_user_id": str(r.owner_user_id) if r.owner_user_id else None,
    }


class CreateRecommendationRequest(BaseModel):
    title: str
    description: str | None = None
    estimated_savings_amount: Decimal
    estimated_savings_kwh: Decimal | None = None
    confidence: Decimal
    ease_of_implementation: str

    @field_validator("title")
    @classmethod
    def title_must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("title must not be blank")
        return v

    @field_validator("estimated_savings_amount")
    @classmethod
    def savings_amount_must_be_non_negative(cls, v: Decimal) -> Decimal:
        if v < 0:
            raise ValueError("estimated_savings_amount must not be negative")
        return v

    @field_validator("confidence")
    @classmethod
    def confidence_must_be_in_range(cls, v: Decimal) -> Decimal:
        if not (Decimal("0") <= v <= Decimal("1")):
            raise ValueError("confidence must be between 0 and 1")
        return v

    @field_validator("ease_of_implementation")
    @classmethod
    def ease_must_be_known(cls, v: str) -> str:
        if v not in ("easy", "medium", "hard"):
            raise ValueError("ease_of_implementation must be 'easy', 'medium' or 'hard'")
        return v


@router.post("/anomalies/{anomaly_id}/recommendations", status_code=status.HTTP_201_CREATED)
async def create_recommendation_from_anomaly(
    anomaly_id: uuid.UUID,
    payload: CreateRecommendationRequest,
    session: dict = Depends(require_permission("recommendations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    anomaly = (await db.execute(
        select(Anomaly).where(Anomaly.id == anomaly_id, Anomaly.organization_id == organization_id)
    )).scalar_one_or_none()
    if anomaly is None:
        raise HTTPException(status_code=404, detail="anomaly not found")

    priority_score = compute_priority_score(
        payload.estimated_savings_amount, payload.confidence, payload.ease_of_implementation)
    recommendation = Recommendation(
        organization_id=organization_id, site_id=anomaly.site_id, anomaly_id=anomaly.id,
        title=payload.title, description=payload.description,
        estimated_savings_amount=payload.estimated_savings_amount,
        estimated_savings_kwh=payload.estimated_savings_kwh, confidence=payload.confidence,
        priority_score=priority_score, status="proposed",
    )
    db.add(recommendation)
    await db.commit()
    return _recommendation_to_dict(recommendation)


class CreateDirectRecommendationRequest(CreateRecommendationRequest):
    site_id: uuid.UUID


@router.post("/recommendations", status_code=status.HTTP_201_CREATED)
async def create_recommendation(
    payload: CreateDirectRecommendationRequest,
    session: dict = Depends(require_permission("recommendations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    site = (await db.execute(
        select(Site).where(Site.id == payload.site_id, Site.organization_id == organization_id)
    )).scalar_one_or_none()
    if site is None:
        raise HTTPException(status_code=404, detail="site not found")

    priority_score = compute_priority_score(
        payload.estimated_savings_amount, payload.confidence, payload.ease_of_implementation)
    recommendation = Recommendation(
        organization_id=organization_id, site_id=site.id, anomaly_id=None,
        title=payload.title, description=payload.description,
        estimated_savings_amount=payload.estimated_savings_amount,
        estimated_savings_kwh=payload.estimated_savings_kwh, confidence=payload.confidence,
        priority_score=priority_score, status="proposed",
    )
    db.add(recommendation)
    await db.commit()
    return _recommendation_to_dict(recommendation)


@router.get("/recommendations")
async def list_recommendations(
    status_filter: str | None = Query(default=None, alias="status"),
    site_id: uuid.UUID | None = None,
    session: dict = Depends(require_permission("recommendations.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(Recommendation).where(Recommendation.organization_id == organization_id)
    if status_filter is not None:
        query = query.where(Recommendation.status == status_filter)
    if site_id is not None:
        query = query.where(Recommendation.site_id == site_id)
    rows = (await db.execute(
        query.order_by(Recommendation.priority_score.desc())
    )).scalars().all()
    if not rows:
        return {"is_empty": True, "recommendations": []}
    return {"is_empty": False, "recommendations": [_recommendation_to_dict(r) for r in rows]}


async def _get_recommendation_or_404(
    db: AsyncSession, organization_id: uuid.UUID, recommendation_id: uuid.UUID,
) -> Recommendation:
    recommendation = (await db.execute(
        select(Recommendation).where(
            Recommendation.id == recommendation_id, Recommendation.organization_id == organization_id)
    )).scalar_one_or_none()
    if recommendation is None:
        raise HTTPException(status_code=404, detail="recommendation not found")
    return recommendation


@router.get("/recommendations/{recommendation_id}")
async def get_recommendation(
    recommendation_id: uuid.UUID,
    session: dict = Depends(require_permission("recommendations.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    recommendation = await _get_recommendation_or_404(db, organization_id, recommendation_id)
    return _recommendation_to_dict(recommendation)


@router.post("/recommendations/{recommendation_id}/approve")
async def approve_recommendation(
    recommendation_id: uuid.UUID,
    session: dict = Depends(require_permission("recommendations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    recommendation = await _get_recommendation_or_404(db, organization_id, recommendation_id)
    if recommendation.status != "proposed":
        raise HTTPException(status_code=409,
                             detail=f"cannot approve a recommendation in status "
                                    f"{recommendation.status!r}")
    recommendation.status = "approved"
    await db.commit()
    return _recommendation_to_dict(recommendation)


@router.post("/recommendations/{recommendation_id}/reject")
async def reject_recommendation(
    recommendation_id: uuid.UUID,
    session: dict = Depends(require_permission("recommendations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    recommendation = await _get_recommendation_or_404(db, organization_id, recommendation_id)
    if recommendation.status != "proposed":
        raise HTTPException(status_code=409,
                             detail=f"cannot reject a recommendation in status "
                                    f"{recommendation.status!r}")
    recommendation.status = "rejected"
    await db.commit()
    return _recommendation_to_dict(recommendation)
