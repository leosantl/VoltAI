import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_post_integrations_creates_with_inactive_status_and_down_health(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    payload = {"type": "modbus_tcp", "name": "Gateway Subestação A",
               "config": {"registers": []}, "credential_ref": "vault://modbus-gw-a"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/integrations", json=payload, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    assert body["organization_id"] == org_id
    assert body["status"] == "inactive"
    assert body["health_status"] == "down"
    assert body["credential_ref"] == "vault://modbus-gw-a"


@pytest.mark.asyncio
async def test_post_integrations_rejects_an_unsupported_type_with_422(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    payload = {"type": "bacnet", "name": "Gateway BACnet"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/integrations", json=payload, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_get_integrations_lists_only_this_organizations_rows(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/integrations", json={"type": "mqtt", "name": "Broker Teste"},
            cookies={COOKIE_NAME: cookie})
        resp = await client.get("/integrations", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["is_empty"] is False
    assert created.json()["id"] in {i["id"] for i in body["integrations"]}


@pytest.mark.asyncio
async def test_get_integrations_is_empty_for_a_fresh_organization(monkeypatch):
    # Deliberately NOT the shared demo org (per this plan's conventions note).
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
        org = Organization(name=f"Integrations Empty Org {suffix}")
        session.add(org)
        await session.flush()
        role = Role(organization_id=org.id, name="integrations_empty_role", is_system_role=False)
        session.add(role)
        await session.flush()
        perm = (await session.execute(
            select(Permission).where(Permission.code == "integrations.read"))).scalar_one()
        session.add(RolePermission(role_id=role.id, permission_id=perm.id))
        user = User(email=f"integrations-empty-{suffix}@test.local")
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
        resp = await client.get("/integrations", cookies={COOKIE_NAME: cookie})
    assert resp.json() == {"is_empty": True, "integrations": []}
