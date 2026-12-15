import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.seed import seed_permissions_and_system_roles


async def _granted_codes(session, role_name: str) -> list[str]:
    role = (await session.execute(
        select(Role).where(Role.name == role_name, Role.organization_id.is_(None))
    )).scalar_one()
    return (await session.execute(
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(RolePermission.role_id == role.id)
    )).scalars().all()


@pytest.mark.asyncio
async def test_read_permissions_are_granted_to_every_system_role():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        for code in ("recommendations.read", "action_plans.read", "notifications.read"):
            permission = (await session.execute(
                select(Permission).where(Permission.code == code))).scalar_one_or_none()
            assert permission is not None, f"{code} must be in PERMISSION_CATALOG"
            for role_name in ("org_admin", "facility_manager", "auditor", "executive_viewer"):
                codes = await _granted_codes(session, role_name)
                assert code in codes, f"{role_name} must have {code}"


@pytest.mark.asyncio
async def test_manage_permissions_are_granted_only_to_org_admin_and_facility_manager():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        for code in ("recommendations.manage", "action_plans.manage"):
            permission = (await session.execute(
                select(Permission).where(Permission.code == code))).scalar_one_or_none()
            assert permission is not None, f"{code} must be in PERMISSION_CATALOG"
            for role_name in ("org_admin", "facility_manager"):
                codes = await _granted_codes(session, role_name)
                assert code in codes, f"{role_name} must have {code}"
            for role_name in ("auditor", "executive_viewer"):
                codes = await _granted_codes(session, role_name)
                assert code not in codes, f"{role_name} must NOT have {code}"
