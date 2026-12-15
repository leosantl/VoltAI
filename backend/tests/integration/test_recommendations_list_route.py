import uuid
import pytest
from fakeredis.aioredis import FakeRedis
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from app.main import app
from app.auth import dependencies
from app.auth.cookies import COOKIE_NAME, sign_session_id
from app.auth.session import SessionStore
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission
from app.models.user import User
from app.models.membership import Membership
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


@pytest.mark.asyncio
async def test_list_recommendations_is_empty_for_a_fresh_organization(monkeypatch):
    # Deliberately NOT the shared demo org (per this plan's conventions note).
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Reco Empty Org {suffix}")
        session.add(org)
        await session.flush()
        role = Role(organization_id=org.id, name="reco_empty_role", is_system_role=False)
        session.add(role)
        await session.flush()
        perm = (await session.execute(
            select(Permission).where(Permission.code == "recommendations.read"))).scalar_one()
        session.add(RolePermission(role_id=role.id, permission_id=perm.id))
        user = User(email=f"reco-empty-{suffix}@test.local")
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
        resp = await client.get("/recommendations", cookies={COOKIE_NAME: cookie})

    assert resp.json() == {"is_empty": True, "recommendations": []}
