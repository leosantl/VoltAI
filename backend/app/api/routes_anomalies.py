import uuid
import datetime
from datetime import timezone as dt_timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.anomaly import Anomaly

router = APIRouter(tags=["anomalies"])


def _anomaly_to_dict(a: Anomaly) -> dict:
    return {
        "id": str(a.id), "organization_id": str(a.organization_id), "site_id": str(a.site_id),
        "meter_id": str(a.meter_id) if a.meter_id else None,
        "detected_at": a.detected_at.isoformat(),
        "period_start": a.period_start.isoformat(), "period_end": a.period_end.isoformat(),
        "anomaly_type": a.anomaly_type, "severity": a.severity,
        "estimated_impact_amount": (
            str(a.estimated_impact_amount) if a.estimated_impact_amount is not None else None
        ),
        "confidence": str(a.confidence), "methodology_version": a.methodology_version,
        "assumptions": a.assumptions, "data_source_ids": [str(x) for x in a.data_source_ids],
        "status": a.status, "explanation_text": a.explanation_text,
    }


@router.get("/anomalies")
async def list_anomalies(
    severity: str | None = None, site_id: uuid.UUID | None = None, status: str | None = None,
    session: dict = Depends(require_permission("anomalies.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(Anomaly).where(Anomaly.organization_id == organization_id)
    if severity is not None:
        query = query.where(Anomaly.severity == severity)
    if site_id is not None:
        query = query.where(Anomaly.site_id == site_id)
    if status is not None:
        query = query.where(Anomaly.status == status)
    rows = (await db.execute(query.order_by(Anomaly.detected_at.desc()))).scalars().all()
    if not rows:
        return {"is_empty": True, "anomalies": []}
    return {"is_empty": False, "anomalies": [_anomaly_to_dict(a) for a in rows]}


@router.get("/anomalies/{anomaly_id}")
async def get_anomaly(
    anomaly_id: uuid.UUID,
    session: dict = Depends(require_permission("anomalies.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    anomaly = (await db.execute(
        select(Anomaly).where(Anomaly.id == anomaly_id, Anomaly.organization_id == organization_id)
    )).scalar_one_or_none()
    if anomaly is None:
        raise HTTPException(status_code=404, detail="anomaly not found")
    return _anomaly_to_dict(anomaly)


@router.post("/anomalies/{anomaly_id}/investigate")
async def investigate_anomaly(
    anomaly_id: uuid.UUID,
    session: dict = Depends(require_permission("anomalies.resolve")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    anomaly = (await db.execute(
        select(Anomaly).where(Anomaly.id == anomaly_id, Anomaly.organization_id == organization_id)
    )).scalar_one_or_none()
    if anomaly is None:
        raise HTTPException(status_code=404, detail="anomaly not found")
    if anomaly.status not in ("open", "investigating"):
        raise HTTPException(status_code=409,
                             detail=f"cannot investigate an anomaly in status {anomaly.status!r}")
    anomaly.status = "investigating"
    await db.commit()
    return _anomaly_to_dict(anomaly)


class ResolveAnomalyRequest(BaseModel):
    cause_note: str

    @field_validator("cause_note")
    @classmethod
    def cause_note_must_not_be_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("cause_note must not be blank")
        return v


@router.post("/anomalies/{anomaly_id}/resolve")
async def resolve_anomaly(
    anomaly_id: uuid.UUID,
    payload: ResolveAnomalyRequest,
    session: dict = Depends(require_permission("anomalies.resolve")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    anomaly = (await db.execute(
        select(Anomaly).where(Anomaly.id == anomaly_id, Anomaly.organization_id == organization_id)
    )).scalar_one_or_none()
    if anomaly is None:
        raise HTTPException(status_code=404, detail="anomaly not found")
    if anomaly.status not in ("open", "investigating"):
        raise HTTPException(status_code=409,
                             detail=f"cannot resolve an anomaly in status {anomaly.status!r}")

    assumptions = dict(anomaly.assumptions or {})
    assumptions["resolution_note"] = payload.cause_note
    assumptions["resolved_by_user_id"] = session["user_id"]
    assumptions["resolved_at"] = datetime.datetime.now(dt_timezone.utc).isoformat()
    anomaly.assumptions = assumptions  # full reassignment: JSONB mutation is not tracked in-place
    anomaly.status = "resolved"
    await db.commit()
    return _anomaly_to_dict(anomaly)
