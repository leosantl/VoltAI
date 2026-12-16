import uuid
import pytest
from fakeredis.aioredis import FakeRedis
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from app.auth import dependencies
from app.auth.cookies import COOKIE_NAME, sign_session_id
from app.auth.session import SessionStore
from app.db import AsyncSessionLocal
from app.main import app
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.role import Role
from app.models.user import User
from tests.integration.test_dashboard_executive_route import _seed_site_with_bill
from tests.integration.test_meters_route_create import _admin_cookie


async def _admin_cookie_for_a_brand_new_org(monkeypatch):
    # The shared demo org (used by `_admin_cookie`) accumulates audited bills across the whole
    # test suite's history (and, in this phase, across sibling work streams running in
    # parallel against the same database) -- it can never be asserted empty. A dedicated,
    # never-before-seen organization is the only reliable way to assert a true "no data yet"
    # response.
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org_admin_role = (await session.execute(
            select(Role).where(Role.name == "org_admin", Role.organization_id.is_(None))
        )).scalar_one()
        org = Organization(name=f"Reports Executive Empty Org {suffix}", status="active")
        session.add(org)
        await session.flush()
        user = User(email=f"reports-exec-empty-{suffix}@example.com", full_name="Empty Org Admin",
                    status="active")
        session.add(user)
        await session.flush()
        session.add(Membership(organization_id=org.id, user_id=user.id, role_id=org_admin_role.id,
                                status="active"))
        await session.commit()
        org_id, user_id = org.id, user.id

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
