import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select, text
from app.main import app
from app.auth import dependencies
from app.auth.cookies import COOKIE_NAME, sign_session_id
from app.auth.session import SessionStore
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.models.role import Role
from app.models.user import User
from app.models.membership import Membership


async def _cookie_for_new_user(monkeypatch, role_name: str) -> tuple[str, str, str]:
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        org_id = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES (:n) RETURNING id"),
            {"n": f"PD Export Org {suffix}"})).scalar()
        await session.commit()
    async with AsyncSessionLocal() as session:
        role = (await session.execute(select(Role).where(
            Role.name == role_name, Role.organization_id.is_(None)))).scalar_one()
        user = User(email=f"pd-export-{suffix}@test.local", full_name="PD Export User")
        session.add(user)
        await session.flush()
        session.add(Membership(organization_id=org_id, user_id=user.id, role_id=role.id,
                                status="active"))
        await session.commit()
        user_id = user.id

    # NOTE (plan divergence, documented in the final report): re-patching
    # dependencies.get_redis to a brand-new FakeRedis() on every call orphans any session
    # created by an earlier call within the same test (that session_id becomes unreachable
    # through the new, empty fake store) -- reuse one fake Redis instance per monkeypatch
    # (i.e. per test), so a test that creates two users (e.g. for a cross-user isolation
    # assertion) keeps both sessions live.
    fake = getattr(monkeypatch, "_shared_fake_redis", None)
    if fake is None:
        fake = FakeRedis()
        monkeypatch._shared_fake_redis = fake
        monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
        # app/api/routes_users.py imports get_redis directly (mirroring routes_auth.py's own
        # `POST /auth/logout`), so it must be patched separately from dependencies.get_redis --
        # the same two-target pattern tests/test_auth_logout.py already established.
        monkeypatch.setattr("app.api.routes_users.get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": str(user_id), "organization_id": str(org_id)})
    return sign_session_id(session_id), str(user_id), str(org_id)


@pytest.mark.asyncio
async def test_export_returns_the_callers_own_profile_and_a_legal_retention_note(monkeypatch):
    cookie, user_id, _ = await _cookie_for_new_user(monkeypatch, "executive_viewer")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                            cookies={COOKIE_NAME: cookie}) as client:
        resp = await client.get("/users/me/personal-data-export")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["profile"]["id"] == user_id
    assert "audit_logs" in body["note"]


@pytest.mark.asyncio
async def test_export_never_includes_another_users_notifications(monkeypatch):
    cookie_a, user_a_id, org_id = await _cookie_for_new_user(monkeypatch, "org_admin")
    _, user_b_id, _ = await _cookie_for_new_user(monkeypatch, "org_admin")

    async for session in tenant_scoped_session(org_id):
        await session.execute(text(
            "INSERT INTO notifications (organization_id, user_id, type, severity, title, body, "
            "channel, status) VALUES (:o, :u, 'system', 'info', 'x', 'x', 'in_app', 'sent')"),
            {"o": org_id, "u": user_b_id})
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                            cookies={COOKIE_NAME: cookie_a}) as client:
        resp = await client.get("/users/me/personal-data-export")
    assert resp.json()["notifications"] == []
