import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_an_integration_created_in_one_org_404s_for_a_different_org(monkeypatch):
    cookie_a, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/integrations", json={"type": "modbus_tcp", "name": "Gateway Org A"},
            cookies={COOKIE_NAME: cookie_a})
    integration_id = created.json()["id"]

    # A second, freshly-seeded org (seed_all is idempotent per-call per this codebase's own
    # precedent -- re-running it against the shared demo org below would be redundant, so this
    # test instead builds its own isolated second organization directly, mirroring Fase 9's own
    # cross-org isolation test shape).
    import uuid
    from fakeredis.aioredis import FakeRedis
    from sqlalchemy import select
    from app.auth import dependencies
    from app.auth.session import SessionStore
    from app.auth.cookies import sign_session_id
    from app.db import AsyncSessionLocal
    from app.models.organization import Organization
    from app.models.role import Role
    from app.models.permission import Permission
    from app.models.role_permission import RolePermission
    from app.models.user import User
    from app.models.membership import Membership

    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Integrations CrossOrg B {suffix}")
        session.add(org_b)
        await session.flush()
        role = Role(organization_id=org_b.id, name="integrations_crossorg_role", is_system_role=False)
        session.add(role)
        await session.flush()
        for code in ("integrations.read", "integrations.manage"):
            perm = (await session.execute(
                select(Permission).where(Permission.code == code))).scalar_one()
            session.add(RolePermission(role_id=role.id, permission_id=perm.id))
        user_b = User(email=f"integrations-crossorg-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        session.add(Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role.id,
                                status="active"))
        await session.commit()
        org_b_id, user_b_id = str(org_b.id), str(user_b.id)

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": user_b_id, "organization_id": org_b_id})
    cookie_b = sign_session_id(session_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        get_resp = await client.get(f"/integrations/{integration_id}", cookies={COOKIE_NAME: cookie_b})
        test_resp = await client.post(
            f"/integrations/{integration_id}/test-connection", cookies={COOKIE_NAME: cookie_b})
        activate_resp = await client.patch(
            f"/integrations/{integration_id}/activate", cookies={COOKIE_NAME: cookie_b})

    assert get_resp.status_code == 404
    assert test_resp.status_code == 404
    assert activate_resp.status_code == 404
