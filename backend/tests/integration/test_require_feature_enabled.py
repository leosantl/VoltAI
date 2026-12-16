import uuid
import pytest
from fastapi import Depends, FastAPI
from httpx import ASGITransport, AsyncClient
from app.auth.dependencies import require_feature_enabled
from app.auth.cookies import COOKIE_NAME, sign_session_id
from app.auth.session import SessionStore
from app.core.redis import get_redis
from app.db import AsyncSessionLocal
from app.models.organization import Organization
from app.models.user import User


test_app = FastAPI()


@test_app.get("/_test/feature-gated")
async def _gated(_: dict = Depends(require_feature_enabled("m8_iot_integration_hub"))):
    return {"ok": True}


@pytest.mark.asyncio
async def test_require_feature_enabled_allows_when_no_flag_row_exists(monkeypatch):
    from fakeredis.aioredis import FakeRedis
    from app.auth import dependencies

    async with AsyncSessionLocal() as session:
        org = Organization(name=f"RequireFeature Allow {uuid.uuid4()}")
        session.add(org)
        await session.flush()
        user = User(email=f"require-feature-{uuid.uuid4()}@test.local")
        session.add(user)
        await session.commit()
        org_id, user_id = str(org.id), str(user.id)

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": user_id, "organization_id": org_id})
    cookie = sign_session_id(session_id)

    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
        resp = await client.get("/_test/feature-gated", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_require_feature_enabled_rejects_when_flag_is_disabled(monkeypatch):
    from fakeredis.aioredis import FakeRedis
    from sqlalchemy import text
    from app.auth import dependencies
    from app.db import tenant_scoped_session

    async with AsyncSessionLocal() as session:
        org = Organization(name=f"RequireFeature Deny {uuid.uuid4()}")
        session.add(org)
        await session.flush()
        user = User(email=f"require-feature-deny-{uuid.uuid4()}@test.local")
        session.add(user)
        await session.commit()
        org_id, user_id = str(org.id), str(user.id)

    async for db in tenant_scoped_session(org_id):
        await db.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key, enabled) "
            "VALUES (:o, 'm8_iot_integration_hub', false)"), {"o": org_id})
        await db.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": user_id, "organization_id": org_id})
    cookie = sign_session_id(session_id)

    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
        resp = await client.get("/_test/feature-gated", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 403
