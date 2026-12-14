import uuid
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
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission
from app.models.organization import Organization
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
    return sign_session_id(session_id), str(membership.organization_id), fake


@pytest.mark.asyncio
async def test_org_b_cannot_read_org_a_site_via_dashboard_routes(monkeypatch):
    cookie_a, org_a_id, fake = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    site_id = None
    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Org A Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        await session.commit()

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Dashboard Iso Org B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="dashboard_role_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        dashboard_read = (await session.execute(
            select(Permission).where(Permission.code == "dashboard.read"))).scalar_one()
        session.add(RolePermission(role_id=role_b.id, permission_id=dashboard_read.id))
        user_b = User(email=f"dashboard-iso-b-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        session.add(Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role_b.id,
                                status="active"))
        await session.commit()

    store = SessionStore(fake)
    session_id_b = await store.create({"user_id": str(user_b.id), "organization_id": str(org_b.id)})
    cookie_b = sign_session_id(session_id_b)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp_consumption = await client.get(
            f"/dashboard/consumption?site_id={site_id}", cookies={COOKIE_NAME: cookie_b})
        resp_portfolio = await client.get("/dashboard/portfolio", cookies={COOKIE_NAME: cookie_b})
        resp_executive = await client.get("/dashboard/executive", cookies={COOKIE_NAME: cookie_b})

    assert resp_consumption.status_code == 404
    assert resp_portfolio.json() == {"is_empty": True, "regions": []}
    assert resp_executive.json() == {"is_empty": True, "ranking": [], "total_cost_amount": None,
                                      "total_consumption_kwh": None}
