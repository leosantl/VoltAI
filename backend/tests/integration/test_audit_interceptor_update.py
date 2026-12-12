import pytest
from sqlalchemy import select, text
from app.db import tenant_scoped_session
from app.models.membership import Membership
from app.models.audit_log import AuditLog
from app.models.role import Role
from app.models.user import User
from app.models.organization import Organization


@pytest.mark.asyncio
async def test_updating_a_membership_status_writes_update_audit_row_with_before_after():
    async for session in tenant_scoped_session(None):
        org = Organization(name="Audit Update Org")
        session.add(org)
        await session.flush()
        # `tenant_scoped_session(None)` sets app.current_org to the
        # null-org sentinel for the whole transaction, but the roles/
        # memberships RLS policies only allow an org-scoped INSERT when
        # app.current_org matches that row's organization_id exactly (see
        # test_rls_roles.py / test_audit_interceptor_insert.py for the
        # same pattern). Narrow it to this org, now that we know its id,
        # so the Role/Membership inserts below are allowed.
        await session.execute(
            text("SELECT set_config('app.current_org', :org, true)"), {"org": str(org.id)})
        user = User(email="audit-update@test.local")
        role = Role(organization_id=org.id, name="audit_update_role", is_system_role=False)
        session.add_all([user, role])
        await session.flush()
        membership = Membership(organization_id=org.id, user_id=user.id, role_id=role.id, status="invited")
        session.add(membership)
        await session.commit()

    async for session in tenant_scoped_session(str(org.id)):
        obj = await session.get(Membership, membership.id)
        obj.status = "active"
        await session.commit()

    async for session in tenant_scoped_session(str(org.id)):
        logs = (await session.execute(
            select(AuditLog).where(AuditLog.entity_id == membership.id, AuditLog.action == "update")
        )).scalars().all()
        assert len(logs) == 1
        assert logs[0].before["status"] == "invited"
        assert logs[0].after["status"] == "active"
