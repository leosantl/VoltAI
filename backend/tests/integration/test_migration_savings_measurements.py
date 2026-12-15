import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org_plan_baseline(conn) -> tuple:
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Measurement Migration Org {uuid.uuid4()}') "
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
        f"INSERT INTO users (email) VALUES ('measure-{uuid.uuid4()}@test.local') RETURNING id"
    ))).scalar()
    plan_id = (await conn.execute(text(
        "INSERT INTO action_plans (organization_id, recommendation_id, title, "
        "owner_user_id, due_date, status) VALUES "
        "(:o, :r, 'Plano', :u, '2027-01-01', 'completed') RETURNING id"),
        {"o": org_id, "r": reco_id, "u": user_id})).scalar()
    baseline_id = (await conn.execute(text(
        "INSERT INTO baselines (organization_id, site_id, action_plan_id, "
        "period_start, period_end, baseline_consumption) VALUES "
        "(:o, :s, :p, '2026-09-01', '2026-12-01', 3000.000) RETURNING id"),
        {"o": org_id, "s": site_id, "p": plan_id})).scalar()
    return org_id, plan_id, baseline_id


@pytest.mark.asyncio
async def test_savings_measurements_table_rejects_an_unknown_savings_type():
    async with engine.begin() as conn:
        org_id, plan_id, baseline_id = await _org_plan_baseline(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO savings_measurements (organization_id, action_plan_id, baseline_id, "
                "method, period_start, period_end, baseline_consumption, actual_consumption, "
                "estimated_savings, savings_type) VALUES "
                "(:o, :p, :b, 'IPMVP_A', '2026-12-01', '2027-03-01', 3000.000, 2400.000, "
                "600.000, 'bogus')"),
                {"o": org_id, "p": plan_id, "b": baseline_id})


@pytest.mark.asyncio
async def test_savings_measurements_table_accepts_a_valid_row_with_defaults():
    async with engine.begin() as conn:
        org_id, plan_id, baseline_id = await _org_plan_baseline(conn)
        row = (await conn.execute(text(
            "INSERT INTO savings_measurements (organization_id, action_plan_id, baseline_id, "
            "method, period_start, period_end, baseline_consumption, actual_consumption, "
            "estimated_savings) VALUES "
            "(:o, :p, :b, 'IPMVP_A', '2026-12-01', '2027-03-01', 3000.000, 2400.000, 600.000) "
            "RETURNING id, savings_type, adjustment_factors, evidence_file_ids, verified_savings"),
            {"o": org_id, "p": plan_id, "b": baseline_id})).one()
        assert row.savings_type == "estimated"
        assert row.adjustment_factors == {}
        assert row.evidence_file_ids == []
        assert row.verified_savings is None


@pytest.mark.asyncio
async def test_savings_measurements_table_allows_a_negative_estimated_savings():
    # A consumption INCREASE after the intervention -- never clamped to zero (Assumption-backed).
    async with engine.begin() as conn:
        org_id, plan_id, baseline_id = await _org_plan_baseline(conn)
        row = (await conn.execute(text(
            "INSERT INTO savings_measurements (organization_id, action_plan_id, baseline_id, "
            "method, period_start, period_end, baseline_consumption, actual_consumption, "
            "estimated_savings) VALUES "
            "(:o, :p, :b, 'IPMVP_A', '2026-12-01', '2027-03-01', 1000.000, 1200.000, -200.000) "
            "RETURNING id, estimated_savings"),
            {"o": org_id, "p": plan_id, "b": baseline_id})).one()
        assert row.estimated_savings == -200
