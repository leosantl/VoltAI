import uuid
import pytest
from fakeredis.aioredis import FakeRedis
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from app.auth import dependencies
from app.auth.cookies import COOKIE_NAME, sign_session_id
from app.auth.session import SessionStore
from app.db import AsyncSessionLocal
from app.main import app
from tests.integration.test_dashboard_executive_route import _seed_site_with_bill
from tests.integration.test_meters_route_create import _admin_cookie


async def _admin_cookie_for_a_brand_new_org(monkeypatch):
    # The shared demo org (used by `_admin_cookie`) accumulates audited bills/audit_logs rows
    # across the whole test suite's history (and, in this phase, across sibling work streams
    # running in parallel against the same database) -- it can never be asserted empty. A
    # dedicated, never-before-seen organization is the only reliable way to assert a true
    # "no data yet" response. Rows are inserted with raw SQL (not the ORM) for the same reason
    # `_seed_site_with_bill` in test_dashboard_executive_route.py does: the audit interceptor
    # hooks the ORM session's flush, so an ORM `session.add(Membership(...))` here would itself
    # create an audit_logs row for the brand new org, defeating the "empty" assertion.
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org_admin_role_id = (await session.execute(text(
            "SELECT id FROM roles WHERE name = 'org_admin' AND organization_id IS NULL"
        ))).scalar_one()
        org_id = (await session.execute(text(
            "INSERT INTO organizations (name, status) VALUES (:n, 'active') RETURNING id"),
            {"n": f"Reports Empty Org {suffix}"})).scalar()
        user_id = (await session.execute(text(
            "INSERT INTO users (email, full_name, status) VALUES (:e, :f, 'active') RETURNING id"),
            {"e": f"reports-empty-{suffix}@example.com", "f": "Empty Org Admin"})).scalar()
        await session.execute(text(
            "INSERT INTO memberships (organization_id, user_id, role_id, status) "
            "VALUES (:o, :u, :r, 'active')"),
            {"o": org_id, "u": user_id, "r": org_admin_role_id})
        await session.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": str(user_id), "organization_id": str(org_id)})
    return sign_session_id(session_id), str(org_id)


@pytest.mark.asyncio
async def test_executive_report_with_no_audited_bills_is_empty_not_fabricated(monkeypatch):
    cookie, _ = await _admin_cookie_for_a_brand_new_org(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/reports/executive", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["lines"] == []


@pytest.mark.asyncio
async def test_executive_report_lines_each_carry_a_traceable_source(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    await _seed_site_with_bill(org_id, f"Exec Report Site {uuid.uuid4()}", "900.00", "500.000")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/reports/executive", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    lines = resp.json()["lines"]
    assert lines
    for line in lines:
        assert line["source_ids"], f"line {line['label']!r} has no traceable source"
