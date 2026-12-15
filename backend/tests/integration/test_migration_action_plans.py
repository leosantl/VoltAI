import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org_site_reco_user(conn) -> tuple:
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Plan Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Plan Site', 100) "
        "RETURNING id"), {"o": org_id})).scalar()
    reco_id = (await conn.execute(text(
        "INSERT INTO recommendations (organization_id, site_id, title, "
        "estimated_savings_amount, confidence, priority_score, status) "
        "VALUES (:o, :s, 'Teste', 100.00, 0.8, 40.000, 'approved') RETURNING id"),
        {"o": org_id, "s": site_id})).scalar()
    user_id = (await conn.execute(text(
        f"INSERT INTO users (email) VALUES ('plan-{uuid.uuid4()}@test.local') RETURNING id"
    ))).scalar()
    return org_id, reco_id, user_id


@pytest.mark.asyncio
async def test_action_plans_table_rejects_an_unknown_status():
    async with engine.begin() as conn:
        org_id, reco_id, user_id = await _org_site_reco_user(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO action_plans (organization_id, recommendation_id, title, "
                "owner_user_id, due_date, status) "
                "VALUES (:o, :r, 'Plano', :u, '2026-02-01', 'bogus')"),
                {"o": org_id, "r": reco_id, "u": user_id})


@pytest.mark.asyncio
async def test_action_plans_table_accepts_a_valid_row_with_default_status():
    async with engine.begin() as conn:
        org_id, reco_id, user_id = await _org_site_reco_user(conn)
        row = (await conn.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date) VALUES (:o, :r, 'Plano', :u, '2026-02-01') "
            "RETURNING id, status"), {"o": org_id, "r": reco_id, "u": user_id})).one()
        assert row.status == "planned"
