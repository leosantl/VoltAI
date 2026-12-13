import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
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


@pytest.mark.asyncio
async def test_post_regions_creates_region_scoped_to_session_org(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    name = f"Southeast {uuid.uuid4()}"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/regions", json={"name": name}, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 201
    body = resp.json()
    assert body["name"] == name
    assert body["organization_id"] == org_id


@pytest.mark.asyncio
async def test_get_regions_does_not_leak_other_orgs_regions(monkeypatch):
    cookie, org_a_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Region Route Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="org_admin_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        sites_read = (await session.execute(
            select(Permission).where(Permission.code == "sites.read"))).scalar_one()
        session.add(RolePermission(role_id=role_b.id, permission_id=sites_read.id))
        user_b = User(email=f"region-iso-b-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        membership_b = Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role_b.id,
                                   status="active")
        session.add(membership_b)
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post("/regions", json={"name": f"Org A Only {suffix}"},
                                     cookies={COOKIE_NAME: cookie})
        assert created.status_code == 201
        region_a_name = created.json()["name"]

        fake = FakeRedis()
        monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
        store = SessionStore(fake)
        session_id_b = await store.create(
            {"user_id": str(user_b.id), "organization_id": str(org_b.id)})
        cookie_b = sign_session_id(session_id_b)

        resp_b = await client.get("/regions", cookies={COOKIE_NAME: cookie_b})
    assert resp_b.status_code == 200
    names_visible_to_b = {r["name"] for r in resp_b.json()}
    assert region_a_name not in names_visible_to_b
