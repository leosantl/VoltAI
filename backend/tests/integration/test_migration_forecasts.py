import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org_and_site(conn) -> tuple:
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Forecast Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Forecast Site', 100) "
        "RETURNING id"), {"o": org_id})).scalar()
    return org_id, site_id


@pytest.mark.asyncio
async def test_forecasts_table_rejects_period_end_before_period_start():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO forecasts (organization_id, site_id, metric, horizon, period_start, "
                "period_end, predicted_value, confidence_low, confidence_high, "
                "methodology_version) VALUES (:o, :s, 'consumption', 'monthly', '2026-02-01', "
                "'2026-01-01', 100, 90, 110, 'linear_seasonal.v1')"), {"o": org_id, "s": site_id})


@pytest.mark.asyncio
async def test_forecasts_table_rejects_confidence_high_below_confidence_low():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO forecasts (organization_id, site_id, metric, horizon, period_start, "
                "period_end, predicted_value, confidence_low, confidence_high, "
                "methodology_version) VALUES (:o, :s, 'consumption', 'monthly', '2026-01-01', "
                "'2026-01-31', 100, 110, 90, 'linear_seasonal.v1')"), {"o": org_id, "s": site_id})


@pytest.mark.asyncio
async def test_forecasts_table_rejects_a_null_confidence_bound():
    # M4-1's hard acceptance criterion ("intervalo nunca omitido") enforced at the database level,
    # not only by application code: a NULL confidence_low/confidence_high can never be stored.
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO forecasts (organization_id, site_id, metric, horizon, period_start, "
                "period_end, predicted_value, confidence_low, confidence_high, "
                "methodology_version) VALUES (:o, :s, 'consumption', 'monthly', '2026-01-01', "
                "'2026-01-31', 100, NULL, 110, 'linear_seasonal.v1')"), {"o": org_id, "s": site_id})


@pytest.mark.asyncio
async def test_forecasts_table_accepts_a_valid_base_row_with_null_scenario_id():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        row = (await conn.execute(text(
            "INSERT INTO forecasts (organization_id, site_id, metric, horizon, period_start, "
            "period_end, predicted_value, confidence_low, confidence_high, methodology_version) "
            "VALUES (:o, :s, 'consumption', 'monthly', '2026-01-01', '2026-01-31', 1000.000, "
            "900.000, 1100.000, 'linear_seasonal.v1') RETURNING id, scenario_id"),
            {"o": org_id, "s": site_id})).one()
        assert row.scenario_id is None
