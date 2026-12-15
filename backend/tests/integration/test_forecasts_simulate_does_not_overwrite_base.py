import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from app.jobs.forecast_generation import run_forecast_generation_for_organization
from app.models.forecast import Forecast
from tests.integration.test_forecasts_list_route import _admin_cookie
from tests.integration.test_forecasts_simulate_route import _seed_site_with_bills_and_readings


def _snapshot(rows):
    return sorted(
        (str(r.id), str(r.site_id), r.metric, r.horizon, r.period_start, r.period_end,
         r.predicted_value, r.confidence_low, r.confidence_high, r.methodology_version,
         r.scenario_id)
        for r in rows
    )


@pytest.mark.asyncio
async def test_running_a_scenario_leaves_the_base_forecast_rows_byte_identical(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    site_id = await _seed_site_with_bills_and_readings(org_id)
    await run_forecast_generation_for_organization(org_id)

    async for session in tenant_scoped_session(org_id):
        before = (await session.execute(
            select(Forecast).where(Forecast.site_id == site_id, Forecast.scenario_id.is_(None))
        )).scalars().all()
    before_snapshot = _snapshot(before)
    assert before_snapshot, "the job must have produced at least one base forecast row to compare"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/forecasts/simulate", json={
            "site_id": site_id, "metric": "consumption", "horizon": "monthly",
            "adjustment_type": "night_consumption_reduction", "reduction_pct": "20",
        }, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200

    async for session in tenant_scoped_session(org_id):
        after = (await session.execute(
            select(Forecast).where(Forecast.site_id == site_id, Forecast.scenario_id.is_(None))
        )).scalars().all()
    after_snapshot = _snapshot(after)

    assert after_snapshot == before_snapshot, (
        "running a scenario simulation must never alter the base (scenario_id IS NULL) "
        "forecast rows"
    )
