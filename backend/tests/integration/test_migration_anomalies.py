import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org_and_site(conn) -> tuple:
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Anomaly Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Anomaly Site', 100) "
        "RETURNING id"), {"o": org_id})).scalar()
    return org_id, site_id


@pytest.mark.asyncio
async def test_anomalies_table_rejects_period_end_before_period_start():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO anomalies (organization_id, site_id, period_start, period_end, "
                "anomaly_type, severity, confidence, methodology_version, explanation_text) "
                "VALUES (:o, :s, '2026-02-01', '2026-01-01', 'spike', 'high', 0.8, 'spike.v1', "
                "'teste')"), {"o": org_id, "s": site_id})


@pytest.mark.asyncio
async def test_anomalies_table_rejects_confidence_above_one():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO anomalies (organization_id, site_id, period_start, period_end, "
                "anomaly_type, severity, confidence, methodology_version, explanation_text) "
                "VALUES (:o, :s, '2026-01-01', '2026-01-01', 'spike', 'high', 1.5, 'spike.v1', "
                "'teste')"), {"o": org_id, "s": site_id})


@pytest.mark.asyncio
async def test_anomalies_table_accepts_a_valid_row_with_array_and_jsonb_round_trip():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        reading_id = str(uuid.uuid4())
        row = (await conn.execute(text(
            "INSERT INTO anomalies (organization_id, site_id, period_start, period_end, "
            "anomaly_type, severity, confidence, methodology_version, explanation_text, "
            "assumptions, data_source_ids) VALUES (:o, :s, '2026-01-01', '2026-01-01', 'spike', "
            "'high', 0.8, 'spike.v1', 'teste', :a, :d) RETURNING id, assumptions, data_source_ids"),
            {"o": org_id, "s": site_id, "a": '{"notes": ["x"]}', "d": [reading_id]})).one()
        assert row.assumptions == {"notes": ["x"]}
        assert [str(x) for x in row.data_source_ids] == [reading_id]
