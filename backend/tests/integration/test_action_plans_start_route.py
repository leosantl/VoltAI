import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_action_plans_list_route import _insert_action_plan


@pytest.mark.asyncio
async def test_start_transitions_planned_to_in_progress_and_sets_started_at(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id = await _insert_action_plan(org_id, status="planned")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/start", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "in_progress"
    assert body["started_at"] is not None


@pytest.mark.asyncio
async def test_start_rejects_an_already_completed_plan(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id = await _insert_action_plan(org_id, status="completed")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/start", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
