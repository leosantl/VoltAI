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
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_action_plans_list_route import _insert_action_plan


@pytest.mark.asyncio
async def test_org_b_cannot_read_or_act_on_org_a_action_plan(monkeypatch):
    cookie_a, org_a_id = await _admin_cookie(monkeypatch)
    plan_id = await _insert_action_plan(org_a_id, status="planned")

    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Plan Iso Org B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="plan_role_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        for code in ("action_plans.read", "action_plans.manage"):
            perm = (await session.execute(select(Permission).where(Permission.code == code))).scalar_one()
            session.add(RolePermission(role_id=role_b.id, permission_id=perm.id))
        user_b = User(email=f"plan-iso-b-{suffix}@test.local")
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
        list_resp = await client.get("/action-plans", cookies={COOKIE_NAME: cookie_b})
        detail_resp = await client.get(f"/action-plans/{plan_id}", cookies={COOKIE_NAME: cookie_b})
        start_resp = await client.post(f"/action-plans/{plan_id}/start", cookies={COOKIE_NAME: cookie_b})
        complete_resp = await client.post(f"/action-plans/{plan_id}/complete",
                                           cookies={COOKIE_NAME: cookie_b})
        cancel_resp = await client.post(f"/action-plans/{plan_id}/cancel",
                                         cookies={COOKIE_NAME: cookie_b})

    assert list_resp.json() == {"is_empty": True, "action_plans": []}
    assert detail_resp.status_code == 404
    assert start_resp.status_code == 404
    assert complete_resp.status_code == 404
    assert cancel_resp.status_code == 404
