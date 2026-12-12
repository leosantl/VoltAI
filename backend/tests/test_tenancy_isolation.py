import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_membership():
    async for session in tenant_scoped_session(None):
        await session.execute(text("INSERT INTO organizations (name) VALUES ('Iso Org A'), ('Iso Org B')"))
        rows = (await session.execute(text(
            "SELECT id FROM organizations WHERE name IN ('Iso Org A','Iso Org B') ORDER BY name"
        ))).all()
        # NOTE: this INSERT itself only succeeds because NULL_ORG_SENTINEL maps to no row match
        # on organizations (which has no RLS policy at all, per data-model.md §4) — organizations
        # is intentionally global, see Task 18.
        org_a_id, org_b_id = rows[0][0], rows[1][0]
        await session.commit()

    async for session in tenant_scoped_session(str(org_a_id)):
        await session.execute(text(
            "INSERT INTO users (email) VALUES ('iso-a@test.local') RETURNING id"))
        user_a_id = (await session.execute(text(
            "SELECT id FROM users WHERE email = 'iso-a@test.local'"))).scalar()
        await session.execute(text(
            "INSERT INTO roles (organization_id, name, is_system_role) VALUES (:o, 'iso_role', false) RETURNING id"),
            {"o": org_a_id})
        role_id = (await session.execute(text(
            "SELECT id FROM roles WHERE name = 'iso_role'"))).scalar()
        await session.execute(text(
            "INSERT INTO memberships (organization_id, user_id, role_id) VALUES (:o, :u, :r) RETURNING id"),
            {"o": org_a_id, "u": user_a_id, "r": role_id})
        membership_id = (await session.execute(text(
            "SELECT id FROM memberships WHERE user_id = :u"), {"u": user_a_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(str(org_b_id)):
        result = await session.execute(
            text("SELECT id FROM memberships WHERE id = :m"), {"m": membership_id})
        assert result.first() is None  # 404-equivalent at the repository layer


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_audit_log():
    async for session in tenant_scoped_session(None):
        await session.execute(text("INSERT INTO organizations (name) VALUES ('Audit Iso A'), ('Audit Iso B')"))
        rows = (await session.execute(text(
            "SELECT id FROM organizations WHERE name IN ('Audit Iso A','Audit Iso B') ORDER BY name"
        ))).all()
        org_a_id, org_b_id = rows[0][0], rows[1][0]
        await session.commit()

    async for session in tenant_scoped_session(str(org_a_id)):
        await session.execute(text(
            "INSERT INTO audit_logs (organization_id, action, entity_type, entity_id) "
            "VALUES (:o, 'create', 'test_entity', :o) RETURNING id"), {"o": org_a_id})
        log_id = (await session.execute(text(
            "SELECT id FROM audit_logs WHERE organization_id = :o"), {"o": org_a_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(str(org_b_id)):
        result = await session.execute(text("SELECT id FROM audit_logs WHERE id = :i"), {"i": log_id})
        assert result.first() is None


@pytest.mark.asyncio
async def test_system_role_visible_cross_org_but_custom_role_is_not():
    async for session in tenant_scoped_session(None):
        await session.execute(text("INSERT INTO organizations (name) VALUES ('Role Iso A'), ('Role Iso B')"))
        rows = (await session.execute(text(
            "SELECT id FROM organizations WHERE name IN ('Role Iso A','Role Iso B') ORDER BY name"
        ))).all()
        org_a_id, org_b_id = rows[0][0], rows[1][0]
        await session.commit()

    async for session in tenant_scoped_session(str(org_a_id)):
        await session.execute(text(
            "INSERT INTO roles (organization_id, name, is_system_role) VALUES (:o, 'role_iso_custom', false)"),
            {"o": org_a_id})
        await session.commit()

    async for session in tenant_scoped_session(str(org_b_id)):
        custom_visible = (await session.execute(text(
            "SELECT count(*) FROM roles WHERE name = 'role_iso_custom'"))).scalar()
        system_visible = (await session.execute(text(
            "SELECT count(*) FROM roles WHERE name = 'org_admin'"))).scalar()
        assert custom_visible == 0
        assert system_visible > 0
