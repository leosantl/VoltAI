import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.seed import seed_permissions_and_system_roles


@pytest.mark.asyncio
async def test_dashboard_read_permission_exists_and_is_granted_to_every_system_role():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        permission = (await session.execute(
            select(Permission).where(Permission.code == "dashboard.read")
        )).scalar_one_or_none()
        assert permission is not None

        for role_name in ("org_admin", "facility_manager", "auditor", "executive_viewer"):
            role = (await session.execute(
                select(Role).where(Role.name == role_name, Role.organization_id.is_(None))
            )).scalar_one()
            granted_codes = (await session.execute(
                select(Permission.code)
                .join(RolePermission, RolePermission.permission_id == Permission.id)
                .where(RolePermission.role_id == role.id)
            )).scalars().all()
            assert "dashboard.read" in granted_codes, f"{role_name} must have dashboard.read"
