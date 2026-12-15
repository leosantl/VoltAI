import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org_and_site(conn) -> tuple:
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Reco Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Reco Site', 100) "
        "RETURNING id"), {"o": org_id})).scalar()
    return org_id, site_id


@pytest.mark.asyncio
async def test_recommendations_table_rejects_an_unknown_status():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO recommendations (organization_id, site_id, title, "
                "estimated_savings_amount, confidence, priority_score, status) "
                "VALUES (:o, :s, 'Teste', 100.00, 0.8, 40.000, 'bogus')"),
                {"o": org_id, "s": site_id})


@pytest.mark.asyncio
async def test_recommendations_table_rejects_a_negative_savings_amount():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO recommendations (organization_id, site_id, title, "
                "estimated_savings_amount, confidence, priority_score) "
                "VALUES (:o, :s, 'Teste', -1.00, 0.8, 40.000)"), {"o": org_id, "s": site_id})


@pytest.mark.asyncio
async def test_recommendations_table_accepts_a_valid_row_with_default_status():
    async with engine.begin() as conn:
        org_id, site_id = await _org_and_site(conn)
        row = (await conn.execute(text(
            "INSERT INTO recommendations (organization_id, site_id, title, "
            "estimated_savings_amount, confidence, priority_score) "
            "VALUES (:o, :s, 'Trocar lampadas', 2500.00, 0.8000, 40.000) "
            "RETURNING id, status"), {"o": org_id, "s": site_id})).one()
        assert row.status == "proposed"
