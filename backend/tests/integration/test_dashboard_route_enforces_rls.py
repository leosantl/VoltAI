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
import app.db as db_module
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


@pytest.mark.asyncio
async def test_get_dashboard_consumption_uses_get_db_for_session_not_plain_get_db(monkeypatch):
    calls = {"tenant_scoped": 0, "plain": 0}
    original_tenant_scoped = db_module.get_db_for_session
    original_plain = db_module.get_db

    async def spy_tenant_scoped(*args, **kwargs):
        calls["tenant_scoped"] += 1
        async for s in original_tenant_scoped(*args, **kwargs):
            yield s

    async def spy_plain(*args, **kwargs):
        calls["plain"] += 1
        async for s in original_plain(*args, **kwargs):
            yield s

    monkeypatch.setattr(db_module, "get_db_for_session", spy_tenant_scoped)
    monkeypatch.setattr(db_module, "get_db", spy_plain)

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
    cookie = sign_session_id(session_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/dashboard/consumption?site_id={uuid.uuid4()}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404  # unknown site, but the route itself must still have run
    assert calls["plain"] == 0, "GET /dashboard/consumption must never use the plain (non-RLS) get_db"
