import pytest
from fakeredis.aioredis import FakeRedis
from fastapi.testclient import TestClient
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME


@pytest.mark.asyncio
async def test_logout_clears_session(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    monkeypatch.setattr("app.api.routes_auth.get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": "u1", "organization_id": "o1"})
    cookie = sign_session_id(session_id)
    client = TestClient(app, cookies={COOKIE_NAME: cookie})
    resp = client.post("/auth/logout")
    assert resp.status_code == 200
    assert await store.get(session_id) is None
