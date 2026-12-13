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
async def test_get_meters_filters_by_site_id(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site_1 = (await client.post("/sites", json={"name": f"Site 1 {suffix}", "area_m2": 10},
                                     cookies={COOKIE_NAME: cookie})).json()
        site_2 = (await client.post("/sites", json={"name": f"Site 2 {suffix}", "area_m2": 10},
                                     cookies={COOKIE_NAME: cookie})).json()
        await client.post("/meters", json={"site_id": site_1["id"], "serial_number": f"SN-1-{suffix}"},
                           cookies={COOKIE_NAME: cookie})
        await client.post("/meters", json={"site_id": site_2["id"], "serial_number": f"SN-2-{suffix}"},
                           cookies={COOKIE_NAME: cookie})

        resp = await client.get(f"/meters?site_id={site_1['id']}", cookies={COOKIE_NAME: cookie})
    serials = {m["serial_number"] for m in resp.json()}
    assert serials == {f"SN-1-{suffix}"}
