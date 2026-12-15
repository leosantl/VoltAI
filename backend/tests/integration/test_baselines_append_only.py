import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _insert_baseline(conn) -> str:
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Baseline AppendOnly Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Site', 100) "
        "RETURNING id"), {"o": org_id})).scalar()
    reco_id = (await conn.execute(text(
        "INSERT INTO recommendations (organization_id, site_id, title, "
        "estimated_savings_amount, confidence, priority_score, status) "
        "VALUES (:o, :s, 'Teste', 100.00, 0.8, 40.000, 'approved') RETURNING id"),
        {"o": org_id, "s": site_id})).scalar()
    user_id = (await conn.execute(text(
        f"INSERT INTO users (email) VALUES ('appendonly-{uuid.uuid4()}@test.local') "
        "RETURNING id"))).scalar()
    plan_id = (await conn.execute(text(
        "INSERT INTO action_plans (organization_id, recommendation_id, title, "
        "owner_user_id, due_date) VALUES (:o, :r, 'Plano', :u, '2027-01-01') RETURNING id"),
        {"o": org_id, "r": reco_id, "u": user_id})).scalar()
    baseline_id = (await conn.execute(text(
        "INSERT INTO baselines (organization_id, site_id, action_plan_id, "
        "period_start, period_end, baseline_consumption) VALUES "
        "(:o, :s, :p, '2026-09-01', '2026-12-01', 3000.000) RETURNING id"),
        {"o": org_id, "s": site_id, "p": plan_id})).scalar()
    return str(baseline_id)


@pytest.mark.asyncio
async def test_baselines_rejects_an_update():
    async with engine.begin() as conn:
        baseline_id = await _insert_baseline(conn)
        with pytest.raises(Exception, match="append-only"):
            await conn.execute(text(
                "UPDATE baselines SET baseline_consumption = 9999.000 WHERE id = :b"),
                {"b": baseline_id})


@pytest.mark.asyncio
async def test_baselines_rejects_a_delete():
    async with engine.begin() as conn:
        baseline_id = await _insert_baseline(conn)
        with pytest.raises(Exception, match="append-only"):
            await conn.execute(text("DELETE FROM baselines WHERE id = :b"), {"b": baseline_id})
