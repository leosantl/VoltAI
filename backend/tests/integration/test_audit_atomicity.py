import pytest
from sqlalchemy import select, text
from app.db import tenant_scoped_session
from app.models.audit_log import AuditLog
from app.models.role import Role
from app.models.organization import Organization


@pytest.mark.asyncio
async def test_rollback_of_main_write_also_rolls_back_its_audit_row():
    async for session in tenant_scoped_session(None):
        org = Organization(name="Audit Atomicity Org")
        session.add(org)
        await session.flush()
        # `tenant_scoped_session(None)` sets app.current_org to the
        # null-org sentinel for the whole transaction, but the roles RLS
        # policy only allows an org-scoped INSERT when app.current_org
        # matches that row's organization_id exactly (see
        # test_audit_interceptor_insert.py / test_rls_roles.py for the
        # same pattern). Narrow it to this org, now that we know its id,
        # so the Role insert below is allowed.
        await session.execute(
            text("SELECT set_config('app.current_org', :org, true)"), {"org": str(org.id)})
        role = Role(organization_id=org.id, name="atomic_role", is_system_role=False)
        session.add(role)
        await session.flush()
        role_id = role.id
        await session.rollback()  # never commits

    async for session in tenant_scoped_session(str(org.id)):
        logs = (await session.execute(
            select(AuditLog).where(AuditLog.entity_id == role_id)
        )).scalars().all()
        assert logs == []  # the audit row was in the same (rolled-back) transaction
