import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie


async def _insert_recommendation(org_id: str, **overrides) -> str:
    defaults = {
        "title": "Teste", "estimated_savings_amount": "100.00", "confidence": "0.8",
        "priority_score": "40.000", "status": "proposed",
    }
    defaults.update(overrides)
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES "
            "(:o, 'List Reco Site', 100) RETURNING id"), {"o": org_id})).scalar()
        reco_id = (await session.execute(text(
            "INSERT INTO recommendations (organization_id, site_id, title, "
            "estimated_savings_amount, confidence, priority_score, status) VALUES "
            "(:o, :s, :title, :estimated_savings_amount, :confidence, :priority_score, :status) "
            "RETURNING id"), {"o": org_id, "s": site_id, **defaults})).scalar()
        await session.commit()
    return str(reco_id)


@pytest.mark.asyncio
async def test_list_recommendations_orders_by_priority_score_descending(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    low_id = await _insert_recommendation(org_id, priority_score="10.000")
    high_id = await _insert_recommendation(org_id, priority_score="90.000")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/recommendations", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    ids_in_order = [r["id"] for r in resp.json()["recommendations"]]
    assert ids_in_order.index(high_id) < ids_in_order.index(low_id)


@pytest.mark.asyncio
async def test_list_recommendations_filters_by_status(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    proposed_id = await _insert_recommendation(org_id, status="proposed")
    approved_id = await _insert_recommendation(org_id, status="approved")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/recommendations?status=approved", cookies={COOKIE_NAME: cookie})

    ids = {r["id"] for r in resp.json()["recommendations"]}
    assert approved_id in ids and proposed_id not in ids
