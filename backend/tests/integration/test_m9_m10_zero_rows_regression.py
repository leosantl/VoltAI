"""M9-1/M10-4's own complementary proof, mirroring Fase 10's M8-4 regression suite exactly: a
brand-new organization with zero feature_flags rows and zero notification_preferences rows must
see every pre-existing screen behave exactly as it did before this phase -- the new tables'
mere existence changes nothing for an organization that has no rows in them."""
import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import AsyncSessionLocal
from fakeredis.aioredis import FakeRedis
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id


async def _fresh_org_admin_cookie(monkeypatch):
    # Rows are inserted with raw SQL (not the ORM), mirroring
    # `_admin_cookie_for_a_brand_new_org` in test_reports_executive_route.py: the audit
    # interceptor hooks the ORM session's flush, so an ORM `session.add(Membership(...))`
    # here would itself create an audit_logs row for the brand new org, which would make
    # /reports/technical's "zero rows" assertion below false for a reason unrelated to this
    # phase's feature_flags/notification_preferences tables.
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        role_id = (await session.execute(text(
            "SELECT id FROM roles WHERE name = 'org_admin' AND organization_id IS NULL"
        ))).scalar_one()
        org_id = (await session.execute(text(
            "INSERT INTO organizations (name, status) VALUES (:n, 'active') RETURNING id"),
            {"n": f"Fase11 ZeroRows Org {suffix}"})).scalar()
        user_id = (await session.execute(text(
            "INSERT INTO users (email, full_name, status) VALUES (:e, :f, 'active') RETURNING id"),
            {"e": f"zero-rows-{suffix}@test.local", "f": "Zero Rows Admin"})).scalar()
        await session.execute(text(
            "INSERT INTO memberships (organization_id, user_id, role_id, status) "
            "VALUES (:o, :u, :r, 'active')"),
            {"o": org_id, "u": user_id, "r": role_id})
        await session.commit()
        org_id, user_id = str(org_id), str(user_id)

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": user_id, "organization_id": org_id})
    return sign_session_id(session_id), org_id


@pytest.mark.asyncio
async def test_integrations_list_still_works_with_zero_feature_flags_rows(monkeypatch):
    cookie, _ = await _fresh_org_admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/integrations", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["is_empty"] is True


@pytest.mark.asyncio
async def test_notifications_list_still_works_with_zero_notification_preferences_rows(monkeypatch):
    cookie, _ = await _fresh_org_admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/notifications", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["is_empty"] is True


@pytest.mark.asyncio
async def test_feature_flags_me_still_works_and_defaults_every_module_enabled(monkeypatch):
    cookie, _ = await _fresh_org_admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/feature-flags/me", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert all(resp.json()["flags"].values())


@pytest.mark.asyncio
async def test_reports_and_benchmarking_are_empty_not_broken_for_a_brand_new_org(monkeypatch):
    cookie, _ = await _fresh_org_admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        exec_resp = await client.get("/reports/executive", cookies={COOKIE_NAME: cookie})
        tech_resp = await client.get("/reports/technical", cookies={COOKIE_NAME: cookie})
        bench_resp = await client.get("/benchmarking", cookies={COOKIE_NAME: cookie})
    assert exec_resp.json()["lines"] == []
    assert tech_resp.json()["lines"] == []
    assert bench_resp.json() == {"groups": [], "excluded": []}
