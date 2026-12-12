import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient
from fakeredis.aioredis import FakeRedis
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, engine
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership
from sqlalchemy import select

app = FastAPI()


@app.get("/needs-users-manage")
async def needs_perm(_=Depends(dependencies.require_permission("users.manage"))):
    return {"ok": True}


@pytest.mark.asyncio
async def test_require_permission_returns_403_when_missing(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": "u-no-perm", "organization_id": "o1"})
    cookie = sign_session_id(session_id)
    client = TestClient(app, cookies={COOKIE_NAME: cookie})
    resp = client.get("/needs-users-manage")
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_require_permission_returns_200_when_granted(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        user = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(select(Membership).where(Membership.user_id == user.id))).scalar_one()
    # Dispose pooled connections opened on this (pytest-asyncio) loop before
    # TestClient drives the app on its own event loop (via anyio's blocking
    # portal); asyncpg connections can't be reused across event loops.
    await engine.dispose()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": str(user.id), "organization_id": str(membership.organization_id)})
    cookie = sign_session_id(session_id)
    client = TestClient(app, cookies={COOKIE_NAME: cookie})
    resp = client.get("/needs-users-manage")
    assert resp.status_code == 200
