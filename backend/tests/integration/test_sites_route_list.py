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
async def test_get_sites_lists_only_session_orgs_sites_and_filters_by_region(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        region_resp = await client.post(
            "/regions", json={"name": f"Filter Region {suffix}"}, cookies={COOKIE_NAME: cookie})
        region_id = region_resp.json()["id"]

        await client.post("/sites", json={"name": f"In Region {suffix}", "area_m2": 10,
                                           "region_id": region_id}, cookies={COOKIE_NAME: cookie})
        await client.post("/sites", json={"name": f"No Region {suffix}", "area_m2": 20},
                           cookies={COOKIE_NAME: cookie})

        all_sites = await client.get("/sites", cookies={COOKIE_NAME: cookie})
        filtered = await client.get(f"/sites?region_id={region_id}", cookies={COOKIE_NAME: cookie})

    all_names = {s["name"] for s in all_sites.json()}
    assert f"In Region {suffix}" in all_names and f"No Region {suffix}" in all_names
    filtered_names = {s["name"] for s in filtered.json()}
    assert filtered_names == {f"In Region {suffix}"}
