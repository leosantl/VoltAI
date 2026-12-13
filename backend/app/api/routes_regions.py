import uuid
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.region import Region

router = APIRouter(tags=["regions"])


class RegionWriteRequest(BaseModel):
    name: str
    parent_region_id: uuid.UUID | None = None
    organization_id: uuid.UUID | None = None  # accepted but always ignored server-side


def _region_to_dict(region: Region) -> dict:
    return {
        "id": str(region.id),
        "organization_id": str(region.organization_id),
        "name": region.name,
        "parent_region_id": str(region.parent_region_id) if region.parent_region_id else None,
    }


@router.post("/regions", status_code=status.HTTP_201_CREATED)
async def create_region(
    payload: RegionWriteRequest,
    session: dict = Depends(require_permission("sites.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    region = Region(organization_id=organization_id, name=payload.name,
                     parent_region_id=payload.parent_region_id)
    db.add(region)
    await db.commit()
    return _region_to_dict(region)


@router.get("/regions")
async def list_regions(
    session: dict = Depends(require_permission("sites.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    rows = (await db.execute(
        select(Region).where(Region.organization_id == organization_id)
    )).scalars().all()
    return [_region_to_dict(r) for r in rows]
