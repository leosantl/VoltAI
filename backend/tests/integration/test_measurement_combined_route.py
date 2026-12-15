import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_savings_measurements_create_route import (
    _insert_completed_plan_with_baseline,
)
from tests.integration.test_baselines_create_route import _insert_plan_without_baseline


@pytest.mark.asyncio
async def test_measurement_view_returns_both_latest_baseline_and_latest_measurement(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _, baseline_id = await _insert_completed_plan_with_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(f"/action-plans/{plan_id}/savings-measurements", json={},
                                     cookies={COOKIE_NAME: cookie})
        resp = await client.get(f"/action-plans/{plan_id}/measurement",
                                 cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["action_plan_id"] == plan_id
    assert body["baseline"]["id"] == baseline_id
    assert body["savings_measurement"]["id"] == created.json()["id"]
    # tela 19 never sums estimated/verified into one number -- both fields are present, distinct.
    assert "estimated_savings" in body["savings_measurement"]
    assert "verified_savings" in body["savings_measurement"]


@pytest.mark.asyncio
async def test_measurement_view_has_nulls_when_nothing_registered_yet(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _ = await _insert_plan_without_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/action-plans/{plan_id}/measurement",
                                 cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert resp.json() == {
        "action_plan_id": plan_id, "baseline": None, "savings_measurement": None,
    }


@pytest.mark.asyncio
async def test_measurement_view_for_an_unknown_plan_404s(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/action-plans/{uuid.uuid4()}/measurement",
                                 cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
