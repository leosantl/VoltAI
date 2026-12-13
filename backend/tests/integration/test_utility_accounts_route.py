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
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _admin_cookie(monkeypatch):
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
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_post_and_get_utility_accounts_scoped_by_site(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site_resp = await client.post(
            "/sites", json={"name": f"UA Route Site {suffix}", "area_m2": 10},
            cookies={COOKIE_NAME: cookie})
        site_id = site_resp.json()["id"]

        created = await client.post(
            "/utility-accounts",
            json={"site_id": site_id, "utility_provider_name": "Light",
                  "account_number": "999", "commodity": "electricity"},
            cookies={COOKIE_NAME: cookie},
        )
        assert created.status_code == 201

        listed = await client.get(f"/utility-accounts?site_id={site_id}", cookies={COOKIE_NAME: cookie})
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.json()[0]["site_id"] == site_id
