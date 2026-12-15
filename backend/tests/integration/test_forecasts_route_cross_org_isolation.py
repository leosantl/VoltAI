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
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission
from app.models.user import User
from app.models.membership import Membership
from tests.integration.test_forecasts_list_route import _admin_cookie, _insert_forecast


@pytest.mark.asyncio
async def test_org_b_cannot_read_or_simulate_against_org_a_forecast(monkeypatch):
    cookie_a, org_a_id = await _admin_cookie(monkeypatch)
    await _insert_forecast(org_a_id)

    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Forecast Iso Org B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="forecast_role_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        for code in ("forecasts.read", "forecasts.simulate"):
            perm = (await session.execute(select(Permission).where(Permission.code == code))).scalar_one()
            session.add(RolePermission(role_id=role_b.id, permission_id=perm.id))
        user_b = User(email=f"forecast-iso-b-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        session.add(Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role_b.id,
                                status="active"))
        await session.commit()
        org_b_id, user_b_id = str(org_b.id), str(user_b.id)

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id_b = await store.create({"user_id": user_b_id, "organization_id": org_b_id})
    cookie_b = sign_session_id(session_id_b)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        list_resp = await client.get("/forecasts", cookies={COOKIE_NAME: cookie_b})
        simulate_resp = await client.post("/forecasts/simulate", json={
            "site_id": str(uuid.uuid4()), "metric": "consumption", "horizon": "monthly",
            "adjustment_type": "night_consumption_reduction", "reduction_pct": "10",
        }, cookies={COOKIE_NAME: cookie_b})

    assert list_resp.json() == {"is_empty": True, "forecasts": []}
    assert simulate_resp.status_code == 404  # org B has no site with this id at all
