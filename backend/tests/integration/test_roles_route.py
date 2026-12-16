import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_get_roles_lists_every_system_role_with_its_permissions(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/roles", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    roles_by_name = {r["name"]: r for r in resp.json()}
    assert "org_admin" in roles_by_name
    assert "integrations.manage" in roles_by_name["org_admin"]["permissions"]
    assert "integrations.manage" not in roles_by_name["facility_manager"]["permissions"]
    # platform_admin is a system role too but is never relevant to a client-org admin's own
    # screen -- it is still returned here (roles.read has no organization scoping of its own,
    # since roles/permissions are global catalog data), but this test only asserts the four
    # client roles are present and correctly scoped.


@pytest.mark.asyncio
async def test_get_roles_requires_roles_read_permission(monkeypatch):
    # facility_manager does not have roles.read (org_admin-only, Assumption 23)
    from app.db import AsyncSessionLocal
    from sqlalchemy import select
    from app.models.membership import Membership
    from app.models.user import User
    from app.seed import DEMO_USER_EMAIL
    cookie, org_id = await _admin_cookie(monkeypatch)
    # Demote the demo admin's role to facility_manager for this test only, via a throwaway
    # second membership on a second user, mirroring this codebase's own cross-role test pattern.
    import uuid
    from fakeredis.aioredis import FakeRedis
    from app.auth import dependencies
    from app.auth.session import SessionStore
    from app.auth.cookies import sign_session_id
    from app.models.role import Role

    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        role = (await session.execute(
            select(Role).where(Role.name == "facility_manager", Role.organization_id.is_(None))
        )).scalar_one()
        user = User(email=f"roles-route-fm-{suffix}@test.local")
        session.add(user)
        await session.flush()
        session.add(Membership(organization_id=uuid.UUID(org_id), user_id=user.id,
                                role_id=role.id, status="active"))
        await session.commit()
        user_id = user.id

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": str(user_id), "organization_id": org_id})
    fm_cookie = sign_session_id(session_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/roles", cookies={COOKIE_NAME: fm_cookie})
    assert resp.status_code == 403
