import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth import oidc
from app.db import AsyncSessionLocal
from app.seed import seed_all


@pytest_asyncio.fixture(autouse=True)
async def seeded_db():
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()


@pytest.mark.asyncio
async def test_login_without_membership_returns_403(monkeypatch):
    monkeypatch.setattr(oidc, "validate_id_token",
                         lambda token: {"sub": "no-such-user", "email": "nobody@nowhere.local"})
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/auth/session", json={"id_token": "whatever"})
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_login_with_membership_returns_200_and_sets_cookie(monkeypatch):
    monkeypatch.setattr(oidc, "validate_id_token",
                         lambda token: {"sub": "demo-sub", "email": "admin@demo.voltai.local"})
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/auth/session", json={"id_token": "whatever"})
    assert resp.status_code == 200
    assert "voltai_session" in resp.cookies
