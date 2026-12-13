import uuid
import pytest
from sqlalchemy import select, text
from app.db import tenant_scoped_session
from app.models.audit_log import AuditLog
from app.models.organization import Organization
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission


@pytest.mark.asyncio
async def test_creating_a_role_permission_does_not_crash_and_is_not_audited():
    # Regression test for a crash found on a genuinely fresh database: the
    # audit interceptor's `entity_id = getattr(obj, "id", None)` assumed
    # every audited model has a single `id` column. RolePermission has a
    # composite primary key (role_id, permission_id) and no `id` column at
    # all, so entity_id silently resolved to None, and audit_logs.entity_id
    # is NOT NULL — any ORM-level INSERT of a RolePermission (e.g. the very
    # first one during `scripts/seed.py` on a fresh DB) crashed with
    # asyncpg.exceptions.NotNullViolationError. RolePermission is now
    # excluded from auditing entirely (see AUDITED_EXCLUDE in
    # app/audit/interceptor.py), the same way AuditLog itself already was,
    # since it's a pure link table with no independently meaningful entity
    # to audit.
    unique_code = f"audit.role_permission.test.{uuid.uuid4().hex[:8]}"
    async for session in tenant_scoped_session(None):
        org = Organization(name="Audit RolePermission Org")
        session.add(org)
        await session.flush()
        # Narrow app.current_org to this org, now that we know its id, so
        # the org-scoped Role INSERT below is allowed under RLS (see
        # test_audit_interceptor_insert.py for the same pattern).
        await session.execute(
            text("SELECT set_config('app.current_org', :org, true)"), {"org": str(org.id)})
        role = Role(organization_id=org.id, name="audit_role_permission_role", is_system_role=False)
        permission = Permission(code=unique_code)
        session.add_all([role, permission])
        await session.flush()

        # This is the exact operation that crashed on a fresh database:
        # inserting a brand-new RolePermission link via the ORM, which
        # exercises the audit interceptor's before_flush/after_flush
        # listeners. It must not raise.
        session.add(RolePermission(role_id=role.id, permission_id=permission.id))
        await session.commit()

    async for session in tenant_scoped_session(str(org.id)):
        logs = (await session.execute(
            select(AuditLog).where(AuditLog.entity_type == "role_permissions")
        )).scalars().all()
        assert logs == []
