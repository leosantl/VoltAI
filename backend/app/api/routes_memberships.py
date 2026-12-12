import uuid
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db
from app.models.membership import Membership

router = APIRouter(tags=["memberships"])


@router.get("/memberships")
async def list_memberships(
    session: dict = Depends(require_permission("users.manage")),
    db: AsyncSession = Depends(get_db),
):
    organization_id = uuid.UUID(session["organization_id"])
    rows = (await db.execute(
        select(Membership).where(Membership.organization_id == organization_id)
    )).scalars().all()
    return [{"id": str(m.id), "user_id": str(m.user_id), "status": m.status} for m in rows]
