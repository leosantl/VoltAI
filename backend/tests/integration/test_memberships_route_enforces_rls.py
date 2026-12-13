"""Regression test for the gap found during the Phase 2 holistic review:

`require_permission` and `routes_memberships.py` both used the plain,
superuser-bound `get_db` session instead of the RLS-enforced,
`voltai_app`-bound `get_db_for_session` — meaning the entire RLS stack built
by Tasks 41-50 never actually ran on a real HTTP request, and cross-org
isolation on the live API was 100% the manual Python
`organization_id == ...` filter, with zero DB-level defense-in-depth.

A plain "seed Org A + Org B, GET /memberships as Org B, assert Org A's rows
are absent" test would NOT prove this gap is closed: the manual Python
filter already produced that exact result before the fix too (see
`test_memberships_route_rbac.py`, which already covers the app-level
filtering behavior). To actually distinguish "DB-level RLS is active" from
"the manual filter happens to work", this test overrides the
`get_db_for_session` FastAPI dependency with a spy that delegates to the
real `tenant_scoped_session` (so route behavior is unchanged) but also
records `SELECT current_user` for the session actually used.

FastAPI's `dependency_overrides` only intercepts a dependency if application
code depends on that *exact* callable. So:
  - Before the fix (route/`require_permission` depended on `get_db`), this
    override would never be invoked at all -- `observed_current_user` stays
    empty, and the first assertion below fails.
  - After the fix, the override is invoked for both `require_permission`'s
    internal permission check and the route handler's own `db` parameter
    (FastAPI dependency-caches both to the same call within one request),
    and `current_user` is `voltai_app` -- the least-privilege, NOBYPASSRLS
    role -- proving the real HTTP request path is genuinely RLS-enforced,
    not just coincidentally correct via the Python-level filter.
"""
import pytest
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select, text
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, get_db_for_session, tenant_scoped_session
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _seed_admin_session(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        admin_membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(admin_membership.organization_id)})
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_get_memberships_route_is_wired_through_the_rls_enforced_voltai_app_session(monkeypatch):
    cookie = await _seed_admin_session(monkeypatch)

    observed_current_user = []

    async def spying_get_db_for_session(session: dict = Depends(dependencies.get_current_session)):
        async for db in tenant_scoped_session(session.get("organization_id")):
            row = await db.execute(text("SELECT current_user"))
            observed_current_user.append(row.scalar())
            yield db

    app.dependency_overrides[get_db_for_session] = spying_get_db_for_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.get("/memberships", cookies={COOKIE_NAME: cookie})
    finally:
        app.dependency_overrides.pop(get_db_for_session, None)

    assert resp.status_code == 200
    assert observed_current_user, (
        "get_db_for_session override was never invoked -- GET /memberships "
        "(or require_permission) is still wired to the plain, superuser-bound "
        "get_db instead of the RLS-enforced get_db_for_session"
    )
    assert all(user == "voltai_app" for user in observed_current_user)


@pytest.mark.asyncio
async def test_post_memberships_route_is_wired_through_the_rls_enforced_voltai_app_session(monkeypatch):
    cookie = await _seed_admin_session(monkeypatch)

    async with AsyncSessionLocal() as session:
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        admin_membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
        new_user = User(email="rls-wiring-check@demo.voltai.local", status="active")
        session.add(new_user)
        await session.commit()

    observed_current_user = []

    async def spying_get_db_for_session(session: dict = Depends(dependencies.get_current_session)):
        async for db in tenant_scoped_session(session.get("organization_id")):
            row = await db.execute(text("SELECT current_user"))
            observed_current_user.append(row.scalar())
            yield db

    app.dependency_overrides[get_db_for_session] = spying_get_db_for_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/memberships",
                json={"user_id": str(new_user.id), "role_id": str(admin_membership.role_id)},
                cookies={COOKIE_NAME: cookie},
            )
    finally:
        app.dependency_overrides.pop(get_db_for_session, None)

    assert resp.status_code == 201
    assert observed_current_user, (
        "get_db_for_session override was never invoked -- POST /memberships "
        "(or require_permission) is still wired to the plain, superuser-bound "
        "get_db instead of the RLS-enforced get_db_for_session"
    )
    assert all(user == "voltai_app" for user in observed_current_user)
