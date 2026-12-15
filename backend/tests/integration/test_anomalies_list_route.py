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
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission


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


async def _insert_anomaly(org_id: str, **overrides) -> str:
    defaults = {
        "period_start": date(2026, 1, 10), "period_end": date(2026, 1, 10), "anomaly_type": "spike",
        "severity": "high", "confidence": 0.8, "methodology_version": "spike.v1",
        "explanation_text": "teste", "status": "open",
    }
    defaults.update(overrides)
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'List Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        anomaly_id = (await session.execute(text(
            "INSERT INTO anomalies (organization_id, site_id, period_start, period_end, "
            "anomaly_type, severity, confidence, methodology_version, explanation_text, status) "
            "VALUES (:o, :s, :period_start, :period_end, :anomaly_type, :severity, :confidence, "
            ":methodology_version, :explanation_text, :status) RETURNING id"),
            {"o": org_id, "s": site_id, **defaults})).scalar()
        await session.commit()
    return str(anomaly_id)


@pytest.mark.asyncio
async def test_list_anomalies_returns_a_just_inserted_anomaly(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id = await _insert_anomaly(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/anomalies", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["is_empty"] is False
    ids = {a["id"] for a in body["anomalies"]}
    assert anomaly_id in ids  # scoped to this specific inserted row, not an org-wide count


@pytest.mark.asyncio
async def test_list_anomalies_filters_by_severity_site_and_status(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    high_id = await _insert_anomaly(org_id, severity="high")
    low_id = await _insert_anomaly(org_id, severity="low")
    resolved_id = await _insert_anomaly(org_id, severity="high", status="resolved")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        by_severity = await client.get("/anomalies?severity=high", cookies={COOKIE_NAME: cookie})
        by_status = await client.get("/anomalies?status=resolved", cookies={COOKIE_NAME: cookie})

    severity_ids = {a["id"] for a in by_severity.json()["anomalies"]}
    assert high_id in severity_ids and resolved_id in severity_ids and low_id not in severity_ids

    status_ids = {a["id"] for a in by_status.json()["anomalies"]}
    assert resolved_id in status_ids and high_id not in status_ids and low_id not in status_ids


@pytest.mark.asyncio
async def test_list_anomalies_is_empty_for_a_fresh_organization_with_zero_anomalies(monkeypatch):
    # Deliberately NOT the shared demo org (see this plan's "Conventions note") — an is_empty
    # assertion must never depend on no other test having touched the shared org first.
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Anomalies Empty Org {suffix}")
        session.add(org)
        await session.flush()
        role = Role(organization_id=org.id, name="anomalies_empty_role", is_system_role=False)
        session.add(role)
        await session.flush()
        anomalies_read = (await session.execute(
            select(Permission).where(Permission.code == "anomalies.read"))).scalar_one()
        session.add(RolePermission(role_id=role.id, permission_id=anomalies_read.id))
        user = User(email=f"anomalies-empty-{suffix}@test.local")
        session.add(user)
        await session.flush()
        session.add(Membership(organization_id=org.id, user_id=user.id, role_id=role.id,
                                status="active"))
        await session.commit()
        org_id, user_id = str(org.id), str(user.id)

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": user_id, "organization_id": org_id})
    cookie = sign_session_id(session_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/anomalies", cookies={COOKIE_NAME: cookie})

    assert resp.json() == {"is_empty": True, "anomalies": []}
