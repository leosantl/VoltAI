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
async def test_get_meter_readings_returns_404_for_unknown_meter(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/meters/{uuid.uuid4()}/readings", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_meter_readings_lists_imported_readings_most_recent_first(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Readings Site {suffix}", "area_m2": 1},
                                   cookies={COOKIE_NAME: cookie})).json()
        meter = (await client.post(
            "/meters", json={"site_id": site["id"], "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie})).json()
        csv_content = (
            "meter_serial_number,ts,value,unit,reading_type\n"
            f"SN-{suffix},2026-01-01T00:00:00,10,kWh,interval\n"
            f"SN-{suffix},2026-01-02T00:00:00,20,kWh,interval\n"
        ).encode("utf-8")
        await client.post(
            "/meters/import-readings", files={"file": ("r.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie})

        resp = await client.get(f"/meters/{meter['id']}/readings", cookies={COOKIE_NAME: cookie})
    readings = resp.json()
    assert len(readings) == 2
    assert readings[0]["ts"] > readings[1]["ts"]  # most recent first


@pytest.mark.asyncio
async def test_org_b_gets_404_reading_org_as_meter_readings(monkeypatch):
    cookie_a = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site_a = (await client.post(
            "/sites", json={"name": f"Org A Readings Site {suffix}", "area_m2": 1},
            cookies={COOKIE_NAME: cookie_a})).json()
        meter_a = (await client.post(
            "/meters", json={"site_id": site_a["id"], "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie_a})).json()
        meter_id = meter_a["id"]

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Readings Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="readings_reader_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        readings_read = (await session.execute(
            select(Permission).where(Permission.code == "readings.read"))).scalar_one()
        session.add(RolePermission(role_id=role_b.id, permission_id=readings_read.id))
        user_b = User(email=f"readings-iso-b-{suffix}@test.local")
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
        resp_b = await client.get(f"/meters/{meter_id}/readings", cookies={COOKIE_NAME: cookie_b})
    assert resp_b.status_code == 404
