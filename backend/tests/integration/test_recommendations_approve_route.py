import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_recommendations_list_route import _insert_recommendation


@pytest.mark.asyncio
async def test_approve_transitions_proposed_to_approved(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="proposed")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/recommendations/{reco_id}/approve", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert resp.json()["status"] == "approved"


@pytest.mark.asyncio
async def test_approve_rejects_an_already_approved_recommendation(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/recommendations/{reco_id}/approve", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
