from datetime import date
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from app.models.user import User
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_recommendations_list_route import _insert_recommendation


async def _insert_action_plan(org_id: str, **overrides) -> str:
    async for session in tenant_scoped_session(org_id):
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        await session.commit()
    reco_id = await _insert_recommendation(org_id, status="approved")
    defaults = {"title": "Plano", "owner_user_id": str(admin_user_id), "due_date": date(2027, 1, 1),
                "status": "planned"}
    defaults.update(overrides)
    async for session in tenant_scoped_session(org_id):
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date, status) VALUES "
            "(:o, :r, :title, :owner_user_id, :due_date, :status) RETURNING id"),
            {"o": org_id, "r": reco_id, **defaults})).scalar()
        await session.commit()
    return str(plan_id)


@pytest.mark.asyncio
async def test_list_action_plans_filters_by_status(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    planned_id = await _insert_action_plan(org_id, status="planned")
    completed_id = await _insert_action_plan(org_id, status="completed")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/action-plans?status=completed", cookies={COOKIE_NAME: cookie})

    ids = {p["id"] for p in resp.json()["action_plans"]}
    assert completed_id in ids and planned_id not in ids


@pytest.mark.asyncio
async def test_list_action_plans_exposes_has_intervention_comparison_flag(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    completed_id = await _insert_action_plan(org_id, status="completed")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/action-plans", cookies={COOKIE_NAME: cookie})

    by_id = {p["id"]: p for p in resp.json()["action_plans"]}
    assert by_id[completed_id]["has_intervention_comparison"] is True


import uuid
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select as sa_select
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id
from app.db import AsyncSessionLocal
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission
from app.models.membership import Membership


@pytest.mark.asyncio
async def test_list_action_plans_is_empty_for_a_fresh_organization(monkeypatch):
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Plan Empty Org {suffix}")
        session.add(org)
        await session.flush()
        role = Role(organization_id=org.id, name="plan_empty_role", is_system_role=False)
        session.add(role)
        await session.flush()
        perm = (await session.execute(
            sa_select(Permission).where(Permission.code == "action_plans.read"))).scalar_one()
        session.add(RolePermission(role_id=role.id, permission_id=perm.id))
        user = User(email=f"plan-empty-{suffix}@test.local")
        session.add(user)
        await session.flush()
        session.add(Membership(organization_id=org.id, user_id=user.id, role_id=role.id,
                                status="active"))
        await session.commit()
        org_id, user_id = str(org.id), str(user.id)

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": user_id, "organization_id": org_id})
    cookie = sign_session_id(session_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/action-plans", cookies={COOKIE_NAME: cookie})

    assert resp.json() == {"is_empty": True, "action_plans": []}
