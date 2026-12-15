import uuid
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.forecast import Forecast
from app.models.site import Site

router = APIRouter(tags=["forecasts"])


def _forecast_to_dict(f: Forecast) -> dict:
    return {
        "id": str(f.id), "organization_id": str(f.organization_id), "site_id": str(f.site_id),
        "metric": f.metric, "horizon": f.horizon,
        "period_start": f.period_start.isoformat(), "period_end": f.period_end.isoformat(),
        "predicted_value": str(f.predicted_value),
        "confidence_low": str(f.confidence_low), "confidence_high": str(f.confidence_high),
        "methodology_version": f.methodology_version,
        "scenario_id": str(f.scenario_id) if f.scenario_id else None,
        "generated_at": f.generated_at.isoformat(),
    }


async def _get_site_or_404(db: AsyncSession, organization_id: uuid.UUID, site_id: uuid.UUID) -> Site:
    site = (await db.execute(
        select(Site).where(Site.id == site_id, Site.organization_id == organization_id)
    )).scalar_one_or_none()
    if site is None:
        raise HTTPException(status_code=404, detail="site not found")
    return site


@router.get("/forecasts")
async def list_forecasts(
    site_id: uuid.UUID | None = None, metric: str | None = None, horizon: str | None = None,
    scenario_id: uuid.UUID | None = None,
    session: dict = Depends(require_permission("forecasts.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(Forecast).where(Forecast.organization_id == organization_id)
    if site_id is not None:
        query = query.where(Forecast.site_id == site_id)
    if metric is not None:
        query = query.where(Forecast.metric == metric)
    if horizon is not None:
        query = query.where(Forecast.horizon == horizon)
    # No `scenario_id` given -> base forecasts only (scenario_id IS NULL). There is no "all
    # scenarios mixed with base" mode in this phase (ADR-0013): pass the exact scenario_id
    # returned once by POST /forecasts/simulate to retrieve that scenario's own rows.
    if scenario_id is not None:
        query = query.where(Forecast.scenario_id == scenario_id)
    else:
        query = query.where(Forecast.scenario_id.is_(None))
    rows = (await db.execute(query.order_by(Forecast.period_start))).scalars().all()
    if not rows:
        return {"is_empty": True, "forecasts": []}
    return {"is_empty": False, "forecasts": [_forecast_to_dict(f) for f in rows]}
