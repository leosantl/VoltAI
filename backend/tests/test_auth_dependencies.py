import pytest
from fastapi import FastAPI, Depends
from fastapi.testclient import TestClient
from fakeredis.aioredis import FakeRedis
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id

app = FastAPI()


@app.get("/protected")
async def protected(session: dict = Depends(dependencies.get_current_session)):
    return {"session": session}


def test_missing_cookie_returns_401():
    client = TestClient(app)
    resp = client.get("/protected")
    assert resp.status_code == 401


def test_invalid_cookie_returns_401():
    client = TestClient(app, cookies={"voltai_session": "garbage"})
    resp = client.get("/protected")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_valid_cookie_returns_session(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": "u1", "organization_id": "o1"})
    cookie = sign_session_id(session_id)
    client = TestClient(app, cookies={"voltai_session": cookie})
    resp = client.get("/protected")
    assert resp.status_code == 200
    assert resp.json()["session"]["user_id"] == "u1"
