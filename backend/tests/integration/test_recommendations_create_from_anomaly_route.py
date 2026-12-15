import uuid
from datetime import date
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select, text
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id), str(membership.organization_id)


async def _insert_anomaly(org_id: str, **overrides) -> tuple[str, str]:
    defaults = {
        "period_start": date(2026, 1, 10), "period_end": date(2026, 1, 10), "anomaly_type": "spike",
        "severity": "high", "confidence": 0.8, "methodology_version": "spike.v1",
        "explanation_text": "teste", "status": overrides.pop("status", "open"),
    }
    defaults.update(overrides)
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Reco Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        anomaly_id = (await session.execute(text(
            "INSERT INTO anomalies (organization_id, site_id, period_start, period_end, "
            "anomaly_type, severity, confidence, methodology_version, explanation_text, status) "
            "VALUES (:o, :s, :period_start, :period_end, :anomaly_type, :severity, :confidence, "
            ":methodology_version, :explanation_text, :status) RETURNING id"),
            {"o": org_id, "s": site_id, **defaults})).scalar()
        await session.commit()
    return str(anomaly_id), str(site_id)


@pytest.mark.asyncio
async def test_create_recommendation_from_anomaly_inherits_its_site_and_computes_priority(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id, site_id = await _insert_anomaly(org_id)

    payload = {
        "title": "Reparar vazamento de ar comprimido",
        "description": "Vazamento identificado na linha principal.",
        "estimated_savings_amount": "2500.00", "estimated_savings_kwh": "1800.000",
        "confidence": "0.8000", "ease_of_implementation": "easy",
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/anomalies/{anomaly_id}/recommendations", json=payload,
                                  cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    assert body["site_id"] == site_id
    assert body["anomaly_id"] == anomaly_id
    assert body["status"] == "proposed"
    assert body["priority_score"] == "40.000"


@pytest.mark.asyncio
async def test_create_recommendation_from_an_unknown_anomaly_404s(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    payload = {
        "title": "Teste", "description": None, "estimated_savings_amount": "100.00",
        "confidence": "0.5000", "ease_of_implementation": "medium",
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/anomalies/{uuid.uuid4()}/recommendations", json=payload,
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_create_recommendation_rejects_an_unknown_ease_value(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id, _ = await _insert_anomaly(org_id)
    payload = {
        "title": "Teste", "estimated_savings_amount": "100.00", "confidence": "0.5000",
        "ease_of_implementation": "impossible",
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/anomalies/{anomaly_id}/recommendations", json=payload,
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422
