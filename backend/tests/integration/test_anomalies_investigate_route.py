import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_anomalies_list_route import _admin_cookie, _insert_anomaly


@pytest.mark.asyncio
async def test_investigate_transitions_open_to_investigating(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id = await _insert_anomaly(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/anomalies/{anomaly_id}/investigate", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert resp.json()["status"] == "investigating"


@pytest.mark.asyncio
async def test_investigate_rejects_an_already_resolved_anomaly(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id = await _insert_anomaly(org_id, status="resolved")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/anomalies/{anomaly_id}/investigate", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 409
