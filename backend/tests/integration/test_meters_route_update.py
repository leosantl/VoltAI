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
async def test_patch_meter_updates_status_and_utility_account(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Patch Meter Site {suffix}", "area_m2": 1},
                                   cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post(
            "/utility-accounts",
            json={"site_id": site["id"], "utility_provider_name": "Light", "account_number": "1"},
            cookies={COOKIE_NAME: cookie})).json()
        created = await client.post(
            "/meters", json={"site_id": site["id"], "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie})
        meter_id = created.json()["id"]

        resp = await client.patch(
            f"/meters/{meter_id}",
            json={"status": "inactive", "utility_account_id": ua["id"]},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 200
    assert resp.json()["status"] == "inactive"
    assert resp.json()["utility_account_id"] == ua["id"]
