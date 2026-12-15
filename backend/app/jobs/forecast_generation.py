import uuid
from sqlalchemy import delete, func, select
from app.analytics.forecast_engine import (
    FORECAST_METHODOLOGY_VERSION, MonthlyObservation, aggregate_annual_forecast,
    forecast_monthly_series,
)
from app.db import tenant_scoped_session
from app.models.energy_bill import EnergyBill
from app.models.forecast import Forecast
from app.models.meter import Meter
from app.models.meter_reading import MeterReading
from app.models.site import Site
from app.models.utility_account import UtilityAccount

FORECAST_HORIZON_MONTHS = 6


async def audited_monthly_history(session, organization_id, site_id, metric: str) -> list[MonthlyObservation]:
    """M4-1's historical basis: ONLY audited energy_bills (never 'imported'/'under_review'/
    'disputed'/'paid'), mirroring `routes_dashboard.py::_audited_consumption_by_month`'s own
    `EnergyBill.status == "audited"` filter exactly — the same AUDITED-only discipline Fase 4/5
    established. Public (no leading underscore): also reused directly by
    `routes_forecasts.py::simulate_forecast` (Task 19) to build the base history a scenario
    adjusts, so both the job and the route always agree on what "history" means."""
    column = EnergyBill.total_consumption if metric == "consumption" else EnergyBill.total_amount
    # NOTE: build the to_char() expression ONCE and reuse it in both SELECT and GROUP BY — building
    # it twice makes PostgreSQL treat them as two different expressions and reject the query with
    # "column ... must appear in the GROUP BY clause" (the exact bug routes_dashboard.py's own
    # comment documents for _audited_consumption_by_month).
    month_label = func.to_char(EnergyBill.reference_month, "YYYY-MM")
    rows = (await session.execute(
        select(month_label, func.sum(column))
        .join(UtilityAccount, UtilityAccount.id == EnergyBill.utility_account_id)
        .where(
            UtilityAccount.site_id == site_id,
            EnergyBill.organization_id == organization_id,
            EnergyBill.status == "audited",
        )
        .group_by(month_label)
    )).all()
    return [MonthlyObservation(period=label, value=total) for label, total in rows]


async def demand_monthly_history(session, site_id) -> list[MonthlyObservation]:
    """M4-3's historical basis: the monthly MAX of `meter_readings` rows with
    `reading_type = 'demand'` (kW) for this site's meters — never derived from `energy_bills`,
    which carries no per-period peak-kW figure in this schema. A site with zero demand-type
    readings yet (bill-only sites, per M8-4) simply has no demand history — no opinion, not a
    guess."""
    month_label = func.to_char(MeterReading.ts, "YYYY-MM")
    rows = (await session.execute(
        select(month_label, func.max(MeterReading.value))
        .join(Meter, Meter.id == MeterReading.meter_id)
        .where(Meter.site_id == site_id, MeterReading.reading_type == "demand")
        .group_by(month_label)
    )).all()
    return [MonthlyObservation(period=label, value=total) for label, total in rows]


async def _replace_base_forecast(
    session, organization_id: str, site_id, metric: str, horizon: str, points,
) -> int:
    """Base forecasts (scenario_id IS NULL) are recomputed outputs, not append-only events like
    anomalies: each run replaces the previous base rows for this exact (site, metric, horizon)
    with freshly computed ones. The `scenario_id.is_(None)` filter below is M4-2's 'não sobrescreve
    a previsão base' guarantee in its *other* direction: regenerating the base must never disturb
    a scenario's own rows for this site (see Task 20's test for the matching proof in the
    simulate-route direction)."""
    await session.execute(delete(Forecast).where(
        Forecast.site_id == site_id, Forecast.metric == metric, Forecast.horizon == horizon,
        Forecast.scenario_id.is_(None),
    ))
    for p in points:
        session.add(Forecast(
            organization_id=uuid.UUID(organization_id), site_id=site_id, metric=metric,
            horizon=horizon, period_start=p.period_start, period_end=p.period_end,
            predicted_value=p.predicted_value, confidence_low=p.confidence_low,
            confidence_high=p.confidence_high, methodology_version=FORECAST_METHODOLOGY_VERSION,
            scenario_id=None,
        ))
    return len(points)


async def run_forecast_generation_for_organization(organization_id: str) -> int:
    """M4-1/M4-3 end to end for one organization: for every site, (re)computes monthly+annual
    consumption/cost forecasts from audited bill history, and a monthly-only peak-demand forecast
    from meter_readings — persisting each as base (`scenario_id IS NULL`) `forecasts` rows through
    `tenant_scoped_session` (RLS-enforced, same as every other job/route in this codebase).
    Returns the number of rows written in this run."""
    created = 0
    async for session in tenant_scoped_session(organization_id):
        sites = (await session.execute(
            select(Site).where(Site.organization_id == organization_id)
        )).scalars().all()

        for site in sites:
            for metric in ("consumption", "cost"):
                history = await audited_monthly_history(session, organization_id, site.id, metric)
                monthly_points = forecast_monthly_series(history, FORECAST_HORIZON_MONTHS)
                if not monthly_points:
                    continue
                created += await _replace_base_forecast(
                    session, organization_id, site.id, metric, "monthly", monthly_points)
                annual_point = aggregate_annual_forecast(monthly_points)
                created += await _replace_base_forecast(
                    session, organization_id, site.id, metric, "annual", [annual_point])

            demand_history = await demand_monthly_history(session, site.id)
            demand_points = forecast_monthly_series(demand_history, FORECAST_HORIZON_MONTHS)
            if demand_points:
                # Monthly horizon only (ADR-0014): a peak kW is never summed across months, so
                # aggregate_annual_forecast (built for summable metrics) is never applied here.
                created += await _replace_base_forecast(
                    session, organization_id, site.id, "demand", "monthly", demand_points)

        await session.commit()
    return created
