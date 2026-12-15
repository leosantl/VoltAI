import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_action_plans_list_route import _insert_action_plan


@pytest.mark.asyncio
async def test_cancel_transitions_planned_to_cancelled_and_reverts_recommendation(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id = await _insert_action_plan(org_id, status="planned")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/cancel", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert resp.json()["status"] == "cancelled"

    async for session in tenant_scoped_session(org_id):
        row = (await session.execute(text(
            "SELECT r.status FROM recommendations r "
            "JOIN action_plans p ON p.recommendation_id = r.id WHERE p.id = :p"),
            {"p": plan_id})).one()
    assert row.status == "approved"  # reverted so it can be replanned


@pytest.mark.asyncio
async def test_cancel_rejects_an_already_completed_plan(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id = await _insert_action_plan(org_id, status="completed")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/cancel", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
