from datetime import date
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_baselines_create_route import (
    _insert_audited_bill, _insert_plan_without_baseline,
)


@pytest.mark.asyncio
async def test_list_baselines_returns_every_version_newest_first(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, site_id = await _insert_plan_without_baseline(org_id)
    await _insert_audited_bill(org_id, site_id, date.today().replace(day=1), 1000)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        first = await client.post(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})
        second = await client.post(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})
        resp = await client.get(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    ids_in_order = [b["id"] for b in resp.json()["baselines"]]
    assert ids_in_order == [second.json()["id"], first.json()["id"]]  # newest first


@pytest.mark.asyncio
async def test_list_baselines_is_empty_for_a_plan_with_no_baseline_yet(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _ = await _insert_plan_without_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})

    assert resp.json() == {"is_empty": True, "baselines": []}
