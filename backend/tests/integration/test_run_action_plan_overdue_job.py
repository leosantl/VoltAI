import uuid
from datetime import date, timedelta
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session
from app.jobs.action_plan_overdue import flag_overdue_action_plans_for_organization


async def _setup_overdue_plan(org_id: str) -> tuple[str, str]:
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES "
            "(:o, 'Overdue Site', 100) RETURNING id"), {"o": org_id})).scalar()
        reco_id = (await session.execute(text(
            "INSERT INTO recommendations (organization_id, site_id, title, "
            "estimated_savings_amount, confidence, priority_score, status) "
            "VALUES (:o, :s, 'Teste', 100.00, 0.8, 40.000, 'approved') RETURNING id"),
            {"o": org_id, "s": site_id})).scalar()
        user_id = (await session.execute(text(
            f"INSERT INTO users (email) VALUES ('overdue-{uuid.uuid4()}@test.local') "
            "RETURNING id"))).scalar()
        past_due = date.today() - timedelta(days=5)
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date, status) VALUES "
            "(:o, :r, 'Plano vencido', :u, :d, 'planned') RETURNING id"),
            {"o": org_id, "r": reco_id, "u": user_id, "d": past_due})).scalar()
        await session.commit()
    return str(plan_id), str(user_id)


@pytest.mark.asyncio
async def test_job_flags_an_overdue_plan_and_notifies_its_owner():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Overdue Job Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    plan_id, user_id = await _setup_overdue_plan(org_id)

    flagged = await flag_overdue_action_plans_for_organization(org_id)
    assert flagged == 1

    async for session in tenant_scoped_session(org_id):
        plan_row = (await session.execute(text(
            "SELECT status FROM action_plans WHERE id = :p"), {"p": plan_id})).one()
        notif_rows = (await session.execute(text(
            "SELECT user_id, type, related_entity_id FROM notifications "
            "WHERE related_entity_id = :p"), {"p": plan_id})).all()
    assert plan_row.status == "overdue"
    assert len(notif_rows) == 1
    assert str(notif_rows[0].user_id) == user_id
    assert notif_rows[0].type == "action_plan_overdue"


@pytest.mark.asyncio
async def test_job_is_idempotent_and_never_duplicates_a_notification():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Overdue Job Idem Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    plan_id, _ = await _setup_overdue_plan(org_id)

    first_run = await flag_overdue_action_plans_for_organization(org_id)
    second_run = await flag_overdue_action_plans_for_organization(org_id)
    assert first_run == 1
    assert second_run == 0  # already 'overdue': no longer matches the job's own WHERE clause

    async for session in tenant_scoped_session(org_id):
        notif_rows = (await session.execute(text(
            "SELECT id FROM notifications WHERE related_entity_id = :p"), {"p": plan_id})).all()
    assert len(notif_rows) == 1
