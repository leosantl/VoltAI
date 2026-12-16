import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.membership import Membership
from app.models.role import Role
from app.models.user import User

router = APIRouter(tags=["memberships"])


@router.get("/memberships")
async def list_memberships(
    session: dict = Depends(require_permission("users.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    # The explicit organization_id filter below is kept as defense-in-depth
    # even though `get_db_for_session` already connects as the RLS-enforced
    # `voltai_app` role with `app.current_org` set for this session's org —
    # belt-and-suspenders, not the only protection.
    organization_id = uuid.UUID(session["organization_id"])
    rows = (await db.execute(
        select(Membership, User.email, User.full_name, Role.name)
        .join(User, User.id == Membership.user_id)
        .join(Role, Role.id == Membership.role_id)
        .where(Membership.organization_id == organization_id)
    )).all()
    return [
        {"id": str(m.id), "user_id": str(m.user_id), "user_email": email,
         "user_full_name": full_name, "role_id": str(m.role_id), "role_name": role_name,
         "status": m.status}
        for m, email, full_name, role_name in rows
    ]


class CreateMembershipRequest(BaseModel):
    user_id: uuid.UUID
    role_id: uuid.UUID
    organization_id: uuid.UUID | None = None  # accepted but always ignored server-side


@router.post("/memberships", status_code=status.HTTP_201_CREATED)
async def create_membership(
    payload: CreateMembershipRequest,
    session: dict = Depends(require_permission("users.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])  # never trust payload.organization_id; also redundant
    # with the RLS policy `voltai_app` is enforced under via get_db_for_session — defense-in-depth.
    membership = Membership(
        organization_id=organization_id,
        user_id=payload.user_id,
        role_id=payload.role_id,
        status="active",
    )
    db.add(membership)
    await db.commit()
    return {"id": str(membership.id), "organization_id": str(membership.organization_id)}


class PatchMembershipRequest(BaseModel):
    role_id: uuid.UUID | None = None
    status: str | None = None


@router.patch("/memberships/{membership_id}")
async def patch_membership(
    membership_id: uuid.UUID,
    payload: PatchMembershipRequest,
    session: dict = Depends(require_permission("users.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    membership = (await db.execute(
        select(Membership).where(Membership.id == membership_id,
                                  Membership.organization_id == organization_id)
    )).scalar_one_or_none()
    if membership is None:
        raise HTTPException(status_code=404, detail="membership not found")
    if payload.role_id is not None:
        membership.role_id = payload.role_id
    if payload.status is not None:
        membership.status = payload.status
    await db.commit()
    return {"id": str(membership.id), "user_id": str(membership.user_id),
            "role_id": str(membership.role_id), "status": membership.status}
