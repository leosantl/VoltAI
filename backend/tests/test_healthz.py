import pytest
from fakeredis.aioredis import FakeRedis
from fastapi.testclient import TestClient
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id


def test_healthz_without_session_returns_401():
    client = TestClient(app)
    resp = client.get("/healthz")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_healthz_with_valid_session_returns_200(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": "u1", "organization_id": "o1"})
    cookie = sign_session_id(session_id)
    client = TestClient(app, cookies={"voltai_session": cookie})
    resp = client.get("/healthz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}
