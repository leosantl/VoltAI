import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_forecast():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Forecast Iso A {suffix}'), ('Forecast Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Forecast Iso A {suffix}"]
    org_b_id = by_name[f"Forecast Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Iso Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        forecast_id = (await session.execute(text(
            "INSERT INTO forecasts (organization_id, site_id, metric, horizon, period_start, "
            "period_end, predicted_value, confidence_low, confidence_high, "
            "methodology_version) VALUES (:o, :s, 'consumption', 'monthly', '2026-01-01', "
            "'2026-01-31', 1000.000, 900.000, 1100.000, 'linear_seasonal.v1') RETURNING id"),
            {"o": org_a_id, "s": site_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM forecasts WHERE id = :f"),
                                         {"f": forecast_id})
        assert result.first() is None
