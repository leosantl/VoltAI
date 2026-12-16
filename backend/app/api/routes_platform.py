import uuid
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from app.auth.dependencies import require_permission
from app.db import platform_scoped_session
from app.models.feature_flag import MODULE_KEYS, FeatureFlag
from app.models.organization import Organization

router = APIRouter(tags=["platform"])


@router.get("/platform/organizations")
async def list_all_organizations(
    session: dict = Depends(require_permission("platform.read")),
):
    async for db in platform_scoped_session():
        rows = (await db.execute(select(Organization))).scalars().all()
    return {"organizations": [
        {"id": str(o.id), "name": o.name, "status": o.status, "is_platform": o.is_platform}
        for o in rows
    ]}


@router.get("/platform/feature-flags")
async def get_feature_flags_for_organization(
    organization_id: uuid.UUID,
    session: dict = Depends(require_permission("platform.read")),
):
    async for db in platform_scoped_session():
        rows = (await db.execute(
            select(FeatureFlag).where(FeatureFlag.organization_id == organization_id)
        )).scalars().all()
    by_key = {r.module_key: r.enabled for r in rows}
    return {"flags": [{"module_key": key, "enabled": by_key.get(key, True)}
                        for key in MODULE_KEYS]}


class PatchFeatureFlagRequest(BaseModel):
    organization_id: uuid.UUID
    module_key: str
    enabled: bool


@router.patch("/platform/feature-flags")
async def patch_feature_flag(
    payload: PatchFeatureFlagRequest,
    session: dict = Depends(require_permission("platform.manage")),
):
    if payload.module_key not in MODULE_KEYS:
        raise HTTPException(status_code=422, detail=f"unknown module_key: {payload.module_key!r}")
    async for db in platform_scoped_session():
        flag = (await db.execute(
            select(FeatureFlag).where(FeatureFlag.organization_id == payload.organization_id,
                                       FeatureFlag.module_key == payload.module_key)
        )).scalar_one_or_none()
        if flag is None:
            flag = FeatureFlag(organization_id=payload.organization_id,
                                module_key=payload.module_key, enabled=payload.enabled)
            db.add(flag)
        else:
            flag.enabled = payload.enabled
        await db.commit()
    return {"organization_id": str(payload.organization_id), "module_key": payload.module_key,
            "enabled": payload.enabled}
