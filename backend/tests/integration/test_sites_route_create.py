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
async def test_post_sites_creates_site_scoped_to_session_org(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/sites",
            json={"name": f"Loja Centro {uuid.uuid4()}", "area_m2": 320.0,
                  "authorized_demand_kw": 75.0, "type": "retail"},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    body = resp.json()
    assert body["organization_id"] == org_id
    assert body["area_m2"] == "320.00" or body["area_m2"] == "320.0"


@pytest.mark.asyncio
async def test_post_sites_rejects_non_positive_area_with_422(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/sites", json={"name": "Bad", "area_m2": 0}, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_post_sites_ignores_client_supplied_organization_id(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    spoofed = "99999999-9999-9999-9999-999999999999"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/sites",
            json={"name": f"Spoof Test {uuid.uuid4()}", "area_m2": 50, "organization_id": spoofed},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    assert resp.json()["organization_id"] == org_id
    assert resp.json()["organization_id"] != spoofed
