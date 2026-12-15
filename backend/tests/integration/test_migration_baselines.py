import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org_site_plan(conn) -> tuple:
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Baseline Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Baseline Site', 100) "
        "RETURNING id"), {"o": org_id})).scalar()
    reco_id = (await conn.execute(text(
        "INSERT INTO recommendations (organization_id, site_id, title, "
        "estimated_savings_amount, confidence, priority_score, status) "
        "VALUES (:o, :s, 'Teste', 100.00, 0.8, 40.000, 'approved') RETURNING id"),
        {"o": org_id, "s": site_id})).scalar()
    user_id = (await conn.execute(text(
        f"INSERT INTO users (email) VALUES ('baseline-{uuid.uuid4()}@test.local') RETURNING id"
    ))).scalar()
    plan_id = (await conn.execute(text(
        "INSERT INTO action_plans (organization_id, recommendation_id, title, "
        "owner_user_id, due_date) VALUES (:o, :r, 'Plano', :u, '2027-01-01') RETURNING id"),
        {"o": org_id, "r": reco_id, "u": user_id})).scalar()
    return org_id, site_id, plan_id


@pytest.mark.asyncio
async def test_baselines_table_rejects_an_unknown_method():
    async with engine.begin() as conn:
        org_id, site_id, plan_id = await _org_site_plan(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO baselines (organization_id, site_id, action_plan_id, method, "
                "period_start, period_end, baseline_consumption) VALUES "
                "(:o, :s, :p, 'bogus', '2026-09-01', '2026-12-01', 3000.000)"),
                {"o": org_id, "s": site_id, "p": plan_id})


@pytest.mark.asyncio
async def test_baselines_table_rejects_a_period_end_not_after_period_start():
    async with engine.begin() as conn:
        org_id, site_id, plan_id = await _org_site_plan(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO baselines (organization_id, site_id, action_plan_id, method, "
                "period_start, period_end, baseline_consumption) VALUES "
                "(:o, :s, :p, 'IPMVP_A', '2026-12-01', '2026-12-01', 3000.000)"),
                {"o": org_id, "s": site_id, "p": plan_id})


@pytest.mark.asyncio
async def test_baselines_table_accepts_a_valid_row_with_defaults():
    async with engine.begin() as conn:
        org_id, site_id, plan_id = await _org_site_plan(conn)
        row = (await conn.execute(text(
            "INSERT INTO baselines (organization_id, site_id, action_plan_id, "
            "period_start, period_end, baseline_consumption) VALUES "
            "(:o, :s, :p, '2026-09-01', '2026-12-01', 3000.000) RETURNING id, method, unit"),
            {"o": org_id, "s": site_id, "p": plan_id})).one()
        assert row.method == "IPMVP_A"
        assert row.unit == "kWh"
