import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_savings_measurements_create_route import (
    _insert_completed_plan_with_baseline,
)


@pytest.mark.asyncio
async def test_list_savings_measurements_returns_the_created_row(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _, _ = await _insert_completed_plan_with_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(f"/action-plans/{plan_id}/savings-measurements", json={},
                                     cookies={COOKIE_NAME: cookie})
        resp = await client.get(f"/action-plans/{plan_id}/savings-measurements",
                                 cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    ids = [m["id"] for m in resp.json()["savings_measurements"]]
    assert created.json()["id"] in ids


@pytest.mark.asyncio
async def test_list_savings_measurements_is_empty_for_a_plan_with_none_yet(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _, _ = await _insert_completed_plan_with_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/action-plans/{plan_id}/savings-measurements",
                                 cookies={COOKIE_NAME: cookie})

    assert resp.json() == {"is_empty": True, "savings_measurements": []}
