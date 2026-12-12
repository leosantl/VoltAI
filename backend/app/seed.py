from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission

PERMISSION_CATALOG = [
    ("users.manage", "Create/update/remove users and memberships"),
    ("users.view", "View users and memberships"),
    ("memberships.manage", "Invite/change roles of memberships"),
]

SYSTEM_ROLES = {
    "org_admin": ["users.manage", "users.view", "memberships.manage"],
    "facility_manager": ["users.view"],
    "auditor": ["users.view"],
    "executive_viewer": [],
}


async def _get_or_create_permission(session: AsyncSession, code: str, description: str) -> Permission:
    existing = (await session.execute(select(Permission).where(Permission.code == code))).scalar_one_or_none()
    if existing:
        return existing
    perm = Permission(code=code, description=description)
    session.add(perm)
    await session.flush()
    return perm


async def _get_or_create_system_role(session: AsyncSession, name: str) -> Role:
    existing = (await session.execute(
        select(Role).where(Role.name == name, Role.organization_id.is_(None))
    )).scalar_one_or_none()
    if existing:
        return existing
    role = Role(name=name, organization_id=None, is_system_role=True)
    session.add(role)
    await session.flush()
    return role


async def seed_permissions_and_system_roles(session: AsyncSession) -> None:
    permissions_by_code: dict[str, Permission] = {}
    for code, description in PERMISSION_CATALOG:
        permissions_by_code[code] = await _get_or_create_permission(session, code, description)

    for role_name, codes in SYSTEM_ROLES.items():
        role = await _get_or_create_system_role(session, role_name)
        for code in codes:
            existing_link = (await session.execute(
                select(RolePermission).where(
                    RolePermission.role_id == role.id,
                    RolePermission.permission_id == permissions_by_code[code].id,
                )
            )).scalar_one_or_none()
            if existing_link is None:
                session.add(RolePermission(role_id=role.id, permission_id=permissions_by_code[code].id))
    await session.flush()
