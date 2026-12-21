"""M10-1's own acceptance criterion: 'todo endpoint sensível checa permissão no backend; teste
cobre tentativa via chamada direta à API (não só via UI).' One table, one test function per
sensitive endpoint, each using a role that does NOT hold the required permission, asserting 403
(never 404, never 500) -- consolidated here so the whole administration surface's RBAC posture
is visible in one file, on top of (not instead of) each route's own dedicated RBAC test from
earlier tasks."""
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from app.main import app
from app.auth.cookies import COOKIE_NAME, sign_session_id
from app.auth.session import SessionStore
from app.auth import dependencies
from app.db import AsyncSessionLocal
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.role import Role
from app.models.user import User
from fakeredis.aioredis import FakeRedis
from tests.integration.test_meters_route_create import _admin_cookie


async def _executive_viewer_cookie(monkeypatch):
    # executive_viewer has none of: audit_logs.read, organizations.manage, roles.read,
    # platform.read, platform.manage (Assumption 22/23) -- the weakest client role for this sweep.
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Fase11 RBAC Org {suffix}")
        session.add(org)
        await session.flush()
        role = (await session.execute(
            select(Role).where(Role.name == "executive_viewer", Role.organization_id.is_(None))
        )).scalar_one()
        user = User(email=f"rbac-sweep-{suffix}@test.local")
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
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_executive_viewer_cannot_read_audit_logs_via_direct_api_call(monkeypatch):
    cookie = await _executive_viewer_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/audit-logs", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_executive_viewer_cannot_patch_organization_settings_via_direct_api_call(monkeypatch):
    cookie = await _executive_viewer_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            "/organizations/me", json={"timezone": "America/Recife"}, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_executive_viewer_cannot_read_roles_catalog_via_direct_api_call(monkeypatch):
    cookie = await _executive_viewer_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/roles", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_executive_viewer_cannot_patch_memberships_via_direct_api_call(monkeypatch):
    cookie = await _executive_viewer_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            f"/memberships/{uuid.uuid4()}", json={"status": "removed"},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 403  # rejected by require_permission before the 404 lookup even runs


@pytest.mark.asyncio
async def test_org_admin_cannot_reach_platform_endpoints_via_direct_api_call(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        orgs_resp = await client.get("/platform/organizations", cookies={COOKIE_NAME: cookie})
        flags_resp = await client.patch(
            "/platform/feature-flags",
            json={"organization_id": str(uuid.uuid4()), "module_key": "m8_iot_integration_hub",
                  "enabled": False},
            cookies={COOKIE_NAME: cookie})
    assert orgs_resp.status_code == 403
    assert flags_resp.status_code == 403
