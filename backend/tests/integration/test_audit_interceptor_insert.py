import pytest
from sqlalchemy import select, text
from app.db import tenant_scoped_session
from app.models.membership import Membership
from app.models.audit_log import AuditLog
from app.models.role import Role
from app.models.user import User
from app.models.organization import Organization


@pytest.mark.asyncio
async def test_creating_a_membership_writes_one_audit_row():
    async for session in tenant_scoped_session(None):
        org = Organization(name="Audit Insert Org")
        session.add(org)
        await session.flush()
        # `tenant_scoped_session(None)` sets app.current_org to the
        # null-org sentinel for the whole transaction, but the roles/
        # memberships RLS policies only allow an org-scoped INSERT when
        # app.current_org matches that row's organization_id exactly (see
        # test_rls_roles.py for the same pattern). Narrow it to this org,
        # now that we know its id, so the Role/Membership inserts below are
        # allowed.
        await session.execute(
            text("SELECT set_config('app.current_org', :org, true)"), {"org": str(org.id)})
        user = User(email="audit-insert@test.local")
        role = Role(organization_id=org.id, name="audit_insert_role", is_system_role=False)
        session.add_all([user, role])
        await session.flush()

        membership = Membership(organization_id=org.id, user_id=user.id, role_id=role.id)
        session.add(membership)
        await session.commit()

    async for session in tenant_scoped_session(str(org.id)):
        logs = (await session.execute(
            select(AuditLog).where(AuditLog.entity_id == membership.id)
        )).scalars().all()
        assert len(logs) == 1
        assert logs[0].action == "create"
        assert logs[0].before is None
        assert logs[0].after is not None
        assert logs[0].entity_type == "memberships"
