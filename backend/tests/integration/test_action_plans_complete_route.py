import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_action_plans_list_route import _insert_action_plan


@pytest.mark.asyncio
async def test_complete_transitions_in_progress_to_completed_and_bumps_recommendation(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id = await _insert_action_plan(org_id, status="in_progress")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/complete", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "completed"
    assert body["completed_at"] is not None

    async for session in tenant_scoped_session(org_id):
        row = (await session.execute(text(
            "SELECT r.status FROM recommendations r "
            "JOIN action_plans p ON p.recommendation_id = r.id WHERE p.id = :p"),
            {"p": plan_id})).one()
    assert row.status == "done"


@pytest.mark.asyncio
async def test_complete_rejects_a_plan_still_only_planned(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id = await _insert_action_plan(org_id, status="planned")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/complete", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
