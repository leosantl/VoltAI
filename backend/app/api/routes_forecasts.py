import uuid
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.analytics.anomaly_detection import night_hours_from_operating_hours
from app.analytics.forecast_engine import aggregate_annual_forecast, forecast_monthly_series
from app.analytics.forecast_scenario import (
    SCENARIO_NIGHT_REDUCTION_METHODOLOGY_VERSION, apply_night_consumption_reduction,
)
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.jobs.forecast_generation import FORECAST_HORIZON_MONTHS, audited_monthly_history
from app.models.forecast import Forecast
from app.models.meter import Meter
from app.models.meter_reading import MeterReading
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


class SimulateForecastRequest(BaseModel):
    site_id: uuid.UUID
    metric: str
    horizon: str
    adjustment_type: str
    reduction_pct: Decimal

    @field_validator("metric")
    @classmethod
    def metric_must_be_supported(cls, v: str) -> str:
        if v not in ("consumption", "cost"):
            raise ValueError("metric must be 'consumption' or 'cost' for a scenario simulation")
        return v

    @field_validator("horizon")
    @classmethod
    def horizon_must_be_supported(cls, v: str) -> str:
        if v not in ("monthly", "annual"):
            raise ValueError("horizon must be 'monthly' or 'annual'")
        return v

    @field_validator("adjustment_type")
    @classmethod
    def adjustment_type_must_be_supported(cls, v: str) -> str:
        if v != "night_consumption_reduction":
            raise ValueError("only 'night_consumption_reduction' is supported in this phase")
        return v

    @field_validator("reduction_pct")
    @classmethod
    def reduction_pct_must_be_in_range(cls, v: Decimal) -> Decimal:
        if not (Decimal("0") <= v <= Decimal("100")):
            raise ValueError("reduction_pct must be between 0 and 100")
        return v


async def _night_share_by_month(db: AsyncSession, site: Site) -> dict[str, Decimal]:
    """Fraction of each historical month's total consumption that falls in this site's night
    hours (reusing Fase 6's `night_hours_from_operating_hours`) — the per-month weight
    `apply_night_consumption_reduction` scales down. A month with no `meter_readings` at all has
    no entry here, so it is left unadjusted by the pure function (no guessed share)."""
    night_hours = night_hours_from_operating_hours(site.operating_hours)
    month_label = func.to_char(MeterReading.ts, "YYYY-MM")
    hour_expr = func.extract("hour", MeterReading.ts)
    rows = (await db.execute(
        select(month_label, hour_expr, func.sum(MeterReading.value))
        .join(Meter, Meter.id == MeterReading.meter_id)
        .where(Meter.site_id == site.id)
        .group_by(month_label, hour_expr)
    )).all()
    totals: dict[str, Decimal] = {}
    night_totals: dict[str, Decimal] = {}
    for label, hour, total in rows:
        totals[label] = totals.get(label, Decimal("0")) + total
        if int(hour) in night_hours:
            night_totals[label] = night_totals.get(label, Decimal("0")) + total
    return {
        label: (night_totals.get(label, Decimal("0")) / totals[label])
        for label in totals if totals[label] > 0
    }


@router.post("/forecasts/simulate")
async def simulate_forecast(
    payload: SimulateForecastRequest,
    session: dict = Depends(require_permission("forecasts.simulate")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    site = await _get_site_or_404(db, organization_id, payload.site_id)

    base_history = await audited_monthly_history(db, organization_id, payload.site_id, payload.metric)
    night_share = await _night_share_by_month(db, site)
    if not night_share:
        raise HTTPException(
            status_code=422,
            detail="cannot simulate: no meter readings available to compute night-hour "
                   "consumption share for this site",
        )

    adjusted_history = apply_night_consumption_reduction(base_history, night_share, payload.reduction_pct)
    monthly_points = forecast_monthly_series(adjusted_history, FORECAST_HORIZON_MONTHS)
    if not monthly_points:
        raise HTTPException(
            status_code=422,
            detail="not enough audited bill history to simulate a forecast for this site/metric "
                   "(minimum 6 months)",
        )
    points = monthly_points if payload.horizon == "monthly" else [aggregate_annual_forecast(monthly_points)]

    scenario_id = uuid.uuid4()
    created_forecasts = []
    for p in points:
        forecast = Forecast(
            organization_id=organization_id, site_id=payload.site_id, metric=payload.metric,
            horizon=payload.horizon, period_start=p.period_start, period_end=p.period_end,
            predicted_value=p.predicted_value, confidence_low=p.confidence_low,
            confidence_high=p.confidence_high,
            methodology_version=SCENARIO_NIGHT_REDUCTION_METHODOLOGY_VERSION,
            scenario_id=scenario_id,
        )
        db.add(forecast)
        created_forecasts.append(forecast)
    # NOTE (deviation from the plan's literal code): the plan re-queries `select(Forecast).where(
    # Forecast.scenario_id == scenario_id)` after `db.commit()`. `get_db_for_session` wraps the
    # whole request in `async with session.begin(): ...`, so an explicit `db.commit()` inside that
    # block ends the transaction the context manager is still tracking; any further `db.execute()`
    # call then raises `InvalidRequestError: Can't operate on closed transaction inside context
    # manager` (confirmed by running the plan's literal code). `AppSessionLocal` is built with
    # `expire_on_commit=False`, so the ORM objects already added above keep their server-generated
    # `id`/`generated_at` (populated via RETURNING on flush) after commit — building the response
    # from those in-memory objects avoids the re-query entirely.
    await db.commit()

    return {"scenario_id": str(scenario_id),
            "forecasts": [_forecast_to_dict(f) for f in created_forecasts]}
