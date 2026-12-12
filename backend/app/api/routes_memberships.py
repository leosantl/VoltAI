import uuid
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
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


class CreateMembershipRequest(BaseModel):
    user_id: uuid.UUID
    role_id: uuid.UUID
    organization_id: uuid.UUID | None = None  # accepted but always ignored server-side


@router.post("/memberships", status_code=status.HTTP_201_CREATED)
async def create_membership(
    payload: CreateMembershipRequest,
    session: dict = Depends(require_permission("users.manage")),
    db: AsyncSession = Depends(get_db),
):
    organization_id = uuid.UUID(session["organization_id"])  # never trust payload.organization_id
    membership = Membership(
        organization_id=organization_id,
        user_id=payload.user_id,
        role_id=payload.role_id,
        status="active",
    )
    db.add(membership)
    await db.commit()
    return {"id": str(membership.id), "organization_id": str(membership.organization_id)}
