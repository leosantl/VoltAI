import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.seed import seed_permissions_and_system_roles

M1_CODES = {"sites.write", "sites.read", "meters.write", "meters.read",
            "readings.write", "readings.read"}


@pytest.mark.asyncio
async def test_m1_permissions_exist_and_are_granted_to_expected_roles():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()

        codes = {p.code for p in (await session.execute(select(Permission))).scalars()}
        assert M1_CODES <= codes

        async def granted_codes(role_name: str) -> set[str]:
            role = (await session.execute(
                select(Role).where(Role.name == role_name, Role.organization_id.is_(None))
            )).scalar_one()
            rows = (await session.execute(
                select(Permission.code)
                .join(RolePermission, RolePermission.permission_id == Permission.id)
                .where(RolePermission.role_id == role.id)
            )).scalars().all()
            return set(rows)

        org_admin_codes = await granted_codes("org_admin")
        facility_manager_codes = await granted_codes("facility_manager")
        auditor_codes = await granted_codes("auditor")
        executive_viewer_codes = await granted_codes("executive_viewer")

        assert M1_CODES <= org_admin_codes
        assert M1_CODES <= facility_manager_codes
        assert {"sites.read", "meters.read", "readings.read"} <= auditor_codes
        assert "sites.write" not in auditor_codes
        assert {"sites.read", "meters.read", "readings.read"} <= executive_viewer_codes
        assert "meters.write" not in executive_viewer_codes
