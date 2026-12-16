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
