import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.models.audit_log import AuditLog
from app.models.membership import Membership
from app.models.role import Role
from app.models.user import User
from tests.integration.test_personal_data_export_route import _cookie_for_new_user


@pytest.mark.asyncio
async def test_deletion_anonymizes_profile_and_deactivates_the_current_membership(monkeypatch):
    cookie, user_id, org_id = await _cookie_for_new_user(monkeypatch, "org_admin")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                            cookies={COOKIE_NAME: cookie}) as client:
        resp = await client.post("/users/me/personal-data-deletion")
    assert resp.status_code == 200, resp.text

    async for session in tenant_scoped_session(org_id):
        row = (await session.execute(text(
            "SELECT email, full_name, status FROM users WHERE id = :u"), {"u": user_id})).one()
        membership_row = (await session.execute(text(
            "SELECT status FROM memberships WHERE user_id = :u AND organization_id = :o"),
            {"u": user_id, "o": org_id})).one()
    assert row.email == f"deleted-user-{user_id}@voltai.invalid"
    assert row.full_name is None
    assert row.status == "inactive"
    assert membership_row.status == "inactive"


@pytest.mark.asyncio
async def test_deletion_invalidates_the_current_session_immediately(monkeypatch):
    cookie, _, _ = await _cookie_for_new_user(monkeypatch, "org_admin")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                            cookies={COOKIE_NAME: cookie}) as client:
        await client.post("/users/me/personal-data-deletion")
        resp = await client.get("/users/me/personal-data-export")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_deletion_writes_an_audit_log_entry_for_the_users_table(monkeypatch):
    cookie, user_id, org_id = await _cookie_for_new_user(monkeypatch, "org_admin")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                            cookies={COOKIE_NAME: cookie}) as client:
        await client.post("/users/me/personal-data-deletion")

    async for session in tenant_scoped_session(org_id):
        rows = (await session.execute(select(AuditLog).where(
            AuditLog.entity_type == "users", AuditLog.entity_id == user_id, AuditLog.action == "update"
        ))).scalars().all()
    assert len(rows) >= 1


@pytest.mark.asyncio
async def test_a_role_with_no_admin_permission_can_still_delete_their_own_data(monkeypatch):
    cookie, _, _ = await _cookie_for_new_user(monkeypatch, "executive_viewer")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                            cookies={COOKIE_NAME: cookie}) as client:
        resp = await client.post("/users/me/personal-data-deletion")
    assert resp.status_code == 200, resp.text


@pytest.mark.asyncio
async def test_deletion_never_touches_another_users_row(monkeypatch):
    """Proves the anonymization UPDATE is scoped to the caller's own user_id only -- a second,
    unrelated user with their own membership in the *same* organization is completely
    untouched by the first user's deletion request."""
    cookie_a, user_a_id, org_id = await _cookie_for_new_user(monkeypatch, "org_admin")

    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        role = (await session.execute(select(Role).where(
            Role.name == "org_admin", Role.organization_id.is_(None)))).scalar_one()
        user_b = User(email=f"pd-export-{suffix}@test.local", full_name="PD Export User B")
        session.add(user_b)
        await session.flush()
        session.add(Membership(organization_id=org_id, user_id=user_b.id, role_id=role.id,
                                status="active"))
        await session.commit()
        user_b_id = str(user_b.id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                            cookies={COOKIE_NAME: cookie_a}) as client:
        resp = await client.post("/users/me/personal-data-deletion")
    assert resp.status_code == 200, resp.text

    async for session in tenant_scoped_session(org_id):
        row_b = (await session.execute(text(
            "SELECT email, full_name, status FROM users WHERE id = :u"),
            {"u": user_b_id})).one()
        membership_b = (await session.execute(text(
            "SELECT status FROM memberships WHERE user_id = :u AND organization_id = :o"),
            {"u": user_b_id, "o": org_id})).one()
    assert "deleted-user-" not in row_b.email
    assert row_b.full_name is not None
    assert row_b.status == "active"
    assert membership_b.status == "active"


@pytest.mark.asyncio
async def test_deletion_only_deactivates_the_current_orgs_membership_not_every_membership(monkeypatch):
    """Per ADR-0029 Assumption 3: deletion/export only ever cover the session's current
    organization, since this codebase has no 'choose organization' step. A user with
    memberships in more than one organization must repeat the request once per organization --
    this proves the *other* membership is left 'active', not silently deactivated too."""
    cookie, user_id, org_id = await _cookie_for_new_user(monkeypatch, "org_admin")

    async for session in tenant_scoped_session(None):
        other_org_id = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES (:n) RETURNING id"),
            {"n": f"PD Export Other Org {uuid.uuid4()}"})).scalar()
        await session.commit()
    async with AsyncSessionLocal() as session:
        role = (await session.execute(select(Role).where(
            Role.name == "org_admin", Role.organization_id.is_(None)))).scalar_one()
        session.add(Membership(organization_id=other_org_id, user_id=uuid.UUID(user_id),
                                role_id=role.id, status="active"))
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test",
                            cookies={COOKIE_NAME: cookie}) as client:
        resp = await client.post("/users/me/personal-data-deletion")
    assert resp.status_code == 200, resp.text

    async for session in tenant_scoped_session(str(other_org_id)):
        other_membership = (await session.execute(text(
            "SELECT status FROM memberships WHERE user_id = :u AND organization_id = :o"),
            {"u": user_id, "o": other_org_id})).one()
    assert other_membership.status == "active"
