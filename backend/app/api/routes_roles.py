from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission

router = APIRouter(tags=["roles"])


@router.get("/roles")
async def list_roles(
    session: dict = Depends(require_permission("roles.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    # Roles/permissions are global catalog data (organization_id IS NULL for every system role),
    # so this is not organization-scoped the way most routes are -- roles.read itself is what
    # gates who may view the catalog at all.
    roles = (await db.execute(select(Role).where(Role.organization_id.is_(None)))).scalars().all()
    result = []
    for role in roles:
        codes = (await db.execute(
            select(Permission.code)
            .join(RolePermission, RolePermission.permission_id == Permission.id)
            .where(RolePermission.role_id == role.id)
        )).scalars().all()
        result.append({"id": str(role.id), "name": role.name, "permissions": sorted(codes)})
    return result
