import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_savings_measurement():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Measure Iso A {suffix}'), ('Measure Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Measure Iso A {suffix}"]
    org_b_id = by_name[f"Measure Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Iso Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        reco_id = (await session.execute(text(
            "INSERT INTO recommendations (organization_id, site_id, title, "
            "estimated_savings_amount, confidence, priority_score, status) "
            "VALUES (:o, :s, 'Teste', 100.00, 0.8, 40.000, 'approved') RETURNING id"),
            {"o": org_a_id, "s": site_id})).scalar()
        user_id = (await session.execute(text(
            f"INSERT INTO users (email) VALUES ('measure-iso-{suffix}@test.local') "
            "RETURNING id"))).scalar()
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date, status) VALUES "
            "(:o, :r, 'Plano', :u, '2027-01-01', 'completed') RETURNING id"),
            {"o": org_a_id, "r": reco_id, "u": user_id})).scalar()
        baseline_id = (await session.execute(text(
            "INSERT INTO baselines (organization_id, site_id, action_plan_id, "
            "period_start, period_end, baseline_consumption) VALUES "
            "(:o, :s, :p, '2026-09-01', '2026-12-01', 3000.000) RETURNING id"),
            {"o": org_a_id, "s": site_id, "p": plan_id})).scalar()
        measurement_id = (await session.execute(text(
            "INSERT INTO savings_measurements (organization_id, action_plan_id, baseline_id, "
            "method, period_start, period_end, baseline_consumption, actual_consumption, "
            "estimated_savings) VALUES "
            "(:o, :p, :b, 'IPMVP_A', '2026-12-01', '2027-03-01', 3000.000, 2400.000, 600.000) "
            "RETURNING id"),
            {"o": org_a_id, "p": plan_id, "b": baseline_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(
            text("SELECT id FROM savings_measurements WHERE id = :m"), {"m": measurement_id})
        assert result.first() is None
