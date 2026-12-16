import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import AsyncSessionLocal
from sqlalchemy import select
from app.models.membership import Membership
from app.models.user import User
from app.seed import PLATFORM_ADMIN_EMAIL, seed_all
from tests.integration.test_meters_route_create import _admin_cookie


async def _platform_admin_cookie(monkeypatch):
    from fakeredis.aioredis import FakeRedis
    from app.auth import dependencies
    from app.auth.session import SessionStore
    from app.auth.cookies import sign_session_id

    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(
            select(User).where(User.email == PLATFORM_ADMIN_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_platform_admin_sees_multiple_organizations(monkeypatch):
    cookie = await _platform_admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/platform/organizations", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    names = [o["name"] for o in resp.json()["organizations"]]
    assert "VoltAI Demo Org" in names
    assert "VoltAI Platform" in names  # the platform org itself is also just a row in the table


@pytest.mark.asyncio
async def test_a_client_org_admin_cannot_reach_the_platform_screen(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/platform/organizations", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 403
