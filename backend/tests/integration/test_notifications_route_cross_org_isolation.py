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
from app.seed import DEMO_USER_EMAIL
from tests.integration.test_notifications_list_route import _admin_cookie, _insert_notification


@pytest.mark.asyncio
async def test_org_b_cannot_read_or_acknowledge_org_a_notification(monkeypatch):
    cookie_a, org_a_id = await _admin_cookie(monkeypatch)
    async with AsyncSessionLocal() as session:
        admin_user_id = str((await session.execute(
            select(User.id).where(User.email == DEMO_USER_EMAIL))).scalar_one())
    notif_id = await _insert_notification(org_a_id, admin_user_id)

    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Notif Iso Org B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="notif_role_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        perm = (await session.execute(
            select(Permission).where(Permission.code == "notifications.read"))).scalar_one()
        session.add(RolePermission(role_id=role_b.id, permission_id=perm.id))
        user_b = User(email=f"notif-iso-b-{suffix}@test.local")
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
        list_resp = await client.get("/notifications", cookies={COOKIE_NAME: cookie_b})
        ack_resp = await client.post(f"/notifications/{notif_id}/acknowledge",
                                      cookies={COOKIE_NAME: cookie_b})

    assert list_resp.json() == {"is_empty": True, "notifications": []}
    assert ack_resp.status_code == 404
