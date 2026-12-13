import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.site import Site

router = APIRouter(tags=["sites"])


class SiteWriteRequest(BaseModel):
    name: str
    region_id: uuid.UUID | None = None
    type: str = "other"
    address: str | None = None
    area_m2: float
    authorized_demand_kw: float | None = None
    status: str = "active"
    organization_id: uuid.UUID | None = None  # accepted but always ignored server-side

    @field_validator("area_m2")
    @classmethod
    def area_must_be_positive(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("area_m2 must be > 0")
        return v

    @field_validator("authorized_demand_kw")
    @classmethod
    def demand_must_be_positive_when_present(cls, v: float | None) -> float | None:
        if v is not None and v <= 0:
            raise ValueError("authorized_demand_kw must be > 0 when informed")
        return v


def _site_to_dict(site: Site) -> dict:
    return {
        "id": str(site.id),
        "organization_id": str(site.organization_id),
        "region_id": str(site.region_id) if site.region_id else None,
        "name": site.name,
        "type": site.type,
        "address": site.address,
        "area_m2": str(site.area_m2),
        "authorized_demand_kw": str(site.authorized_demand_kw) if site.authorized_demand_kw is not None else None,
        "status": site.status,
    }


@router.post("/sites", status_code=status.HTTP_201_CREATED)
async def create_site(
    payload: SiteWriteRequest,
    session: dict = Depends(require_permission("sites.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    site = Site(
        organization_id=organization_id, name=payload.name, region_id=payload.region_id,
        type=payload.type, address=payload.address, area_m2=payload.area_m2,
        authorized_demand_kw=payload.authorized_demand_kw, status=payload.status,
    )
    db.add(site)
    await db.commit()
    return _site_to_dict(site)


@router.get("/sites")
async def list_sites(
    region_id: uuid.UUID | None = None,
    session: dict = Depends(require_permission("sites.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(Site).where(Site.organization_id == organization_id)
    if region_id is not None:
        query = query.where(Site.region_id == region_id)
    rows = (await db.execute(query)).scalars().all()
    return [_site_to_dict(s) for s in rows]


@router.get("/sites/{site_id}")
async def get_site(
    site_id: uuid.UUID,
    session: dict = Depends(require_permission("sites.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    site = (await db.execute(
        select(Site).where(Site.id == site_id, Site.organization_id == organization_id)
    )).scalar_one_or_none()
    if site is None:
        raise HTTPException(status_code=404, detail="site not found")
    return _site_to_dict(site)


class SiteUpdateRequest(BaseModel):
    name: str | None = None
    region_id: uuid.UUID | None = None
    type: str | None = None
    address: str | None = None
    area_m2: float | None = None
    authorized_demand_kw: float | None = None
    status: str | None = None

    @field_validator("area_m2")
    @classmethod
    def area_must_be_positive(cls, v: float | None) -> float | None:
        if v is not None and v <= 0:
            raise ValueError("area_m2 must be > 0")
        return v

    @field_validator("authorized_demand_kw")
    @classmethod
    def demand_must_be_positive_when_present(cls, v: float | None) -> float | None:
        if v is not None and v <= 0:
            raise ValueError("authorized_demand_kw must be > 0 when informed")
        return v


@router.patch("/sites/{site_id}")
async def update_site(
    site_id: uuid.UUID,
    payload: SiteUpdateRequest,
    session: dict = Depends(require_permission("sites.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    site = (await db.execute(
        select(Site).where(Site.id == site_id, Site.organization_id == organization_id)
    )).scalar_one_or_none()
    if site is None:
        raise HTTPException(status_code=404, detail="site not found")
    for field_name, value in payload.model_dump(exclude_unset=True).items():
        setattr(site, field_name, value)
    await db.commit()
    return _site_to_dict(site)
