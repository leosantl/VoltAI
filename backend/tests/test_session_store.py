import pytest
from fakeredis.aioredis import FakeRedis
from app.auth.session import SessionStore


@pytest.mark.asyncio
async def test_create_and_get_session_roundtrip():
    store = SessionStore(FakeRedis(), ttl_seconds=60)
    session_id = await store.create({"user_id": "u1", "organization_id": "o1"})
    data = await store.get(session_id)
    assert data == {"user_id": "u1", "organization_id": "o1"}


@pytest.mark.asyncio
async def test_get_missing_session_returns_none():
    store = SessionStore(FakeRedis(), ttl_seconds=60)
    assert await store.get("does-not-exist") is None


@pytest.mark.asyncio
async def test_delete_removes_session():
    store = SessionStore(FakeRedis(), ttl_seconds=60)
    session_id = await store.create({"user_id": "u1"})
    await store.delete(session_id)
    assert await store.get(session_id) is None
