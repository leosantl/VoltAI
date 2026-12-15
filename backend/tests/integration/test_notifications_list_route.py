import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select, text
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission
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
    return sign_session_id(session_id), str(membership.organization_id)


async def _insert_notification(org_id: str, user_id: str, **overrides) -> str:
    defaults = {"type": "action_plan_overdue", "severity": "warning", "title": "Titulo",
                "body": "Corpo", "status": "sent"}
    defaults.update(overrides)
    async for session in tenant_scoped_session(org_id):
        notif_id = (await session.execute(text(
            "INSERT INTO notifications (organization_id, user_id, type, severity, title, body, "
            "status) VALUES (:o, :u, :type, :severity, :title, :body, :status) RETURNING id"),
            {"o": org_id, "u": user_id, **defaults})).scalar()
        await session.commit()
    return str(notif_id)


@pytest.mark.asyncio
async def test_list_notifications_returns_only_the_current_users_own_rows(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncSessionLocal() as session:
        admin_user_id = str((await session.execute(
            select(User.id).where(User.email == DEMO_USER_EMAIL))).scalar_one())

    mine_id = await _insert_notification(org_id, admin_user_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/notifications", cookies={COOKIE_NAME: cookie})

    ids = {n["id"] for n in resp.json()["notifications"]}
    assert mine_id in ids


@pytest.mark.asyncio
async def test_list_notifications_filters_by_status(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncSessionLocal() as session:
        admin_user_id = str((await session.execute(
            select(User.id).where(User.email == DEMO_USER_EMAIL))).scalar_one())

    sent_id = await _insert_notification(org_id, admin_user_id, status="sent")
    acked_id = await _insert_notification(org_id, admin_user_id, status="acknowledged")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/notifications?status=acknowledged", cookies={COOKIE_NAME: cookie})

    ids = {n["id"] for n in resp.json()["notifications"]}
    assert acked_id in ids and sent_id not in ids


@pytest.mark.asyncio
async def test_list_notifications_is_empty_for_a_fresh_user(monkeypatch):
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Notif Empty Org {suffix}")
        session.add(org)
        await session.flush()
        role = Role(organization_id=org.id, name="notif_empty_role", is_system_role=False)
        session.add(role)
        await session.flush()
        perm = (await session.execute(
            select(Permission).where(Permission.code == "notifications.read"))).scalar_one()
        session.add(RolePermission(role_id=role.id, permission_id=perm.id))
        user = User(email=f"notif-empty-{suffix}@test.local")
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
        resp = await client.get("/notifications", cookies={COOKIE_NAME: cookie})

    assert resp.json() == {"is_empty": True, "notifications": []}
