import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership
from app.models.role import Role
from sqlalchemy import select


@pytest.mark.asyncio
async def test_org_admin_can_list_memberships_facility_manager_gets_403(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin_user = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        admin_membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin_user.id)
        )).scalar_one()
        fm_role = (await session.execute(
            select(Role).where(Role.name == "facility_manager", Role.organization_id.is_(None))
        )).scalar_one()
        fm_user = User(email="fm@demo.voltai.local", status="active")
        session.add(fm_user)
        await session.flush()
        session.add(Membership(organization_id=admin_membership.organization_id, user_id=fm_user.id,
                                role_id=fm_role.id, status="active"))
        await session.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)

    admin_session_id = await store.create(
        {"user_id": str(admin_user.id), "organization_id": str(admin_membership.organization_id)})
    fm_session_id = await store.create(
        {"user_id": str(fm_user.id), "organization_id": str(admin_membership.organization_id)})

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        admin_resp = await client.get("/memberships", cookies={COOKIE_NAME: sign_session_id(admin_session_id)})
        fm_resp = await client.get("/memberships", cookies={COOKIE_NAME: sign_session_id(fm_session_id)})

    assert admin_resp.status_code == 200
    assert fm_resp.status_code == 403
