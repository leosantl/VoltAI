import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie


async def _insert_site(org_id: str) -> str:
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES "
            "(:o, 'Direct Reco Site', 100) RETURNING id"), {"o": org_id})).scalar()
        await session.commit()
    return str(site_id)


@pytest.mark.asyncio
async def test_create_recommendation_directly_requires_an_explicit_site_id(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    site_id = await _insert_site(org_id)

    payload = {
        "site_id": site_id, "title": "Ajustar setpoint do ar-condicionado",
        "estimated_savings_amount": "1000.00", "confidence": "0.9500",
        "ease_of_implementation": "medium",
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/recommendations", json=payload, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    assert body["site_id"] == site_id
    assert body["anomaly_id"] is None
    assert body["priority_score"] == "11.400"


@pytest.mark.asyncio
async def test_create_recommendation_directly_404s_for_an_unknown_site(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    payload = {
        "site_id": str(uuid.uuid4()), "title": "Teste", "estimated_savings_amount": "100.00",
        "confidence": "0.5000", "ease_of_implementation": "hard",
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/recommendations", json=payload, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
