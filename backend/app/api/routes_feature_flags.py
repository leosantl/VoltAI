from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import get_current_session
from app.db import get_db_for_session
from app.models.feature_flag import MODULE_KEYS
from app.tenancy.feature_flags import is_module_enabled

router = APIRouter(tags=["feature-flags"])


@router.get("/feature-flags/me")
async def get_my_feature_flags(
    session: dict = Depends(get_current_session),
    db: AsyncSession = Depends(get_db_for_session),
):
    # No dedicated permission: knowing your OWN organization's module availability is not
    # sensitive -- any authenticated member of the org may read it, used by the frontend to
    # decide what to show in navigation (M10-4's own "esconde a navegação" half).
    organization_id = session["organization_id"]
    flags = {key: await is_module_enabled(db, organization_id, key) for key in MODULE_KEYS}
    return {"flags": flags}
