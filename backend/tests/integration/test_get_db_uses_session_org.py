import pytest
from fastapi import FastAPI, Depends
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import text
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import get_db_for_session

app = FastAPI()


@app.get("/whoami-org")
async def whoami_org(db=Depends(get_db_for_session)):
    row = await db.execute(text("SELECT current_setting('app.current_org', true)"))
    return {"current_org": row.scalar()}


@pytest.mark.asyncio
async def test_get_db_for_session_sets_current_org_from_cookie(monkeypatch):
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": "u1", "organization_id": "11111111-1111-1111-1111-111111111111"})
    cookie = sign_session_id(session_id)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/whoami-org", cookies={COOKIE_NAME: cookie})
    assert resp.json()["current_org"] == "11111111-1111-1111-1111-111111111111"
