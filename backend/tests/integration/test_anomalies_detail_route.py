import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_anomalies_list_route import _admin_cookie, _insert_anomaly


@pytest.mark.asyncio
async def test_get_anomaly_detail_returns_full_payload(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id = await _insert_anomaly(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/anomalies/{anomaly_id}", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == anomaly_id
    assert body["anomaly_type"] == "spike"
    assert body["status"] == "open"
    assert "confidence" in body and "assumptions" in body and "data_source_ids" in body


@pytest.mark.asyncio
async def test_get_anomaly_detail_404s_for_an_unknown_id_in_the_same_org(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/anomalies/{uuid.uuid4()}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
