import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership
from app.models.audit_log import AuditLog


@pytest.mark.asyncio
async def test_post_memberships_creates_both_membership_and_audit_row(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        admin_membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
        new_user = User(email="e2e-audit@demo.voltai.local", status="active")
        session.add(new_user)
        await session.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(admin_membership.organization_id)})
    cookie = sign_session_id(session_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/memberships",
            json={"user_id": str(new_user.id), "role_id": str(admin_membership.role_id)},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    new_membership_id = resp.json()["id"]

    async for session in tenant_scoped_session(str(admin_membership.organization_id)):
        logs = (await session.execute(
            select(AuditLog).where(AuditLog.entity_id == uuid.UUID(new_membership_id))
        )).scalars().all()
        assert len(logs) == 1
        assert logs[0].action == "create"
