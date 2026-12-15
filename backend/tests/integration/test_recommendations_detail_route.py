import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_recommendations_list_route import _insert_recommendation


@pytest.mark.asyncio
async def test_get_recommendation_detail_returns_full_payload(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/recommendations/{reco_id}", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert resp.json()["id"] == reco_id


@pytest.mark.asyncio
async def test_get_recommendation_detail_404s_for_an_unknown_id(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/recommendations/{uuid.uuid4()}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
