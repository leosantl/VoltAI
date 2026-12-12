import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.membership import Membership
from app.models.role_permission import RolePermission
from app.models.permission import Permission


async def load_permission_codes(session: AsyncSession, user_id: uuid.UUID, organization_id: uuid.UUID) -> set[str]:
    stmt = (
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .join(Membership, Membership.role_id == RolePermission.role_id)
        .where(
            Membership.user_id == user_id,
            Membership.organization_id == organization_id,
            Membership.status == "active",
        )
    )
    rows = (await session.execute(stmt)).scalars().all()
    return set(rows)
