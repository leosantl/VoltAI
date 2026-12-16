import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.organization import Organization

router = APIRouter(tags=["organizations"])


def _org_to_dict(org: Organization) -> dict:
    return {"id": str(org.id), "name": org.name, "legal_id": org.legal_id, "sector": org.sector,
            "status": org.status, "timezone": org.timezone,
            "retention_policy": org.retention_policy}


async def _get_my_org(db: AsyncSession, organization_id: uuid.UUID) -> Organization:
    org = (await db.execute(
        select(Organization).where(Organization.id == organization_id))).scalar_one_or_none()
    if org is None:
        raise HTTPException(status_code=404, detail="organization not found")
    return org


@router.get("/organizations/me")
async def get_my_organization(
    session: dict = Depends(require_permission("organizations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    org = await _get_my_org(db, uuid.UUID(session["organization_id"]))
    return _org_to_dict(org)


class PatchOrganizationRequest(BaseModel):
    timezone: str | None = None
    retention_policy: dict | None = None


@router.patch("/organizations/me")
async def patch_my_organization(
    payload: PatchOrganizationRequest,
    session: dict = Depends(require_permission("organizations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    org = await _get_my_org(db, uuid.UUID(session["organization_id"]))
    if payload.timezone is not None:
        org.timezone = payload.timezone
    if payload.retention_policy is not None:
        org.retention_policy = payload.retention_policy
    await db.commit()
    return _org_to_dict(org)
