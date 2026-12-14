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
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_get_meter_by_id_returns_404_for_unknown_id(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/meters/{uuid.uuid4()}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_meter_by_id_returns_the_meter(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Detail Meter Site {suffix}", "area_m2": 1},
                                   cookies={COOKIE_NAME: cookie})).json()
        created = await client.post(
            "/meters", json={"site_id": site["id"], "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie})
        meter_id = created.json()["id"]
        resp = await client.get(f"/meters/{meter_id}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["id"] == meter_id


@pytest.mark.asyncio
async def test_org_b_gets_404_reading_org_as_meter(monkeypatch):
    cookie_a = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site_a_resp = await client.post(
            "/sites", json={"name": f"Org A Meter Detail Site {suffix}", "area_m2": 10},
            cookies={COOKIE_NAME: cookie_a})
        site_a_id = site_a_resp.json()["id"]
        meter_a_resp = await client.post(
            "/meters", json={"site_id": site_a_id, "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie_a})
        meter_id = meter_a_resp.json()["id"]

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Meter Detail Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="meter_reader_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        meters_read = (await session.execute(
            select(Permission).where(Permission.code == "meters.read"))).scalar_one()
        session.add(RolePermission(role_id=role_b.id, permission_id=meters_read.id))
        user_b = User(email=f"meter-detail-iso-b-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        session.add(Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role_b.id,
                                status="active"))
        await session.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id_b = await store.create({"user_id": str(user_b.id), "organization_id": str(org_b.id)})
    cookie_b = sign_session_id(session_id_b)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp_b = await client.get(f"/meters/{meter_id}", cookies={COOKIE_NAME: cookie_b})
    assert resp_b.status_code == 404
