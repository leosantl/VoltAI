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
async def test_post_meters_creates_meter_for_an_existing_site(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site_resp = await client.post(
            "/sites", json={"name": f"Meter Route Site {suffix}", "area_m2": 10},
            cookies={COOKIE_NAME: cookie})
        site_id = site_resp.json()["id"]

        resp = await client.post(
            "/meters", json={"site_id": site_id, "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    assert resp.json()["organization_id"] == org_id
    assert resp.json()["site_id"] == site_id


from app.models.organization import Organization
from app.models.role import Role
from app.models.site import Site as SiteModel


@pytest.mark.asyncio
async def test_post_meters_with_site_from_another_org_is_rejected_with_404(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Meter Create Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        site_b = SiteModel(organization_id=org_b.id, name=f"Org B Site {suffix}", area_m2=10)
        session.add(site_b)
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/meters", json={"site_id": str(site_b.id), "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_post_meters_without_site_id_is_rejected_with_422(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/meters", json={"serial_number": "SN-NO-SITE"}, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_post_meters_ignores_client_supplied_organization_id(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    spoofed = "99999999-9999-9999-9999-999999999999"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site_resp = await client.post(
            "/sites", json={"name": f"Spoof Meter Site {suffix}", "area_m2": 10},
            cookies={COOKIE_NAME: cookie})
        site_id = site_resp.json()["id"]
        resp = await client.post(
            "/meters",
            json={"site_id": site_id, "serial_number": f"SN-{suffix}", "organization_id": spoofed},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    assert resp.json()["organization_id"] == org_id
    assert resp.json()["organization_id"] != spoofed
