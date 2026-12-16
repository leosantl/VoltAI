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


NEW_CODES = [
    "reports.read", "reports.export", "benchmarking.read",
    "notification_preferences.manage", "audit_logs.read", "organizations.manage",
    "roles.read", "platform.read", "platform.manage",
]

BROAD_CODES = ["reports.read", "reports.export", "benchmarking.read",
               "notification_preferences.manage"]
ORG_ADMIN_ONLY_CODES = ["audit_logs.read", "organizations.manage", "roles.read"]


@pytest.mark.asyncio
async def test_all_fase11_permission_codes_exist_in_the_catalog():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()
        for code in NEW_CODES:
            perm = (await session.execute(
                select(Permission).where(Permission.code == code))).scalar_one_or_none()
            assert perm is not None, f"{code} must be in PERMISSION_CATALOG"


@pytest.mark.asyncio
async def test_broad_codes_are_granted_to_every_client_role():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()
        for role_name in ("org_admin", "facility_manager", "auditor", "executive_viewer"):
            codes = await _granted_codes(session, role_name)
            for code in BROAD_CODES:
                assert code in codes, f"{role_name} must have {code}"


@pytest.mark.asyncio
async def test_org_admin_only_codes_are_restricted():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()
        admin_codes = await _granted_codes(session, "org_admin")
        for code in ORG_ADMIN_ONLY_CODES:
            assert code in admin_codes
        for role_name in ("facility_manager", "executive_viewer"):
            codes = await _granted_codes(session, role_name)
            for code in ORG_ADMIN_ONLY_CODES:
                assert code not in codes, f"{role_name} must NOT have {code}"


@pytest.mark.asyncio
async def test_audit_logs_read_is_also_granted_to_auditor():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()
        codes = await _granted_codes(session, "auditor")
        assert "audit_logs.read" in codes


@pytest.mark.asyncio
async def test_platform_admin_role_exists_with_exactly_two_permissions_and_no_client_permissions():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()
        codes = set(await _granted_codes(session, "platform_admin"))
        assert codes == {"platform.read", "platform.manage"}
