import uuid
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.feature_flag import FeatureFlag


async def is_module_enabled(db: AsyncSession, organization_id, module_key: str) -> bool:
    """ADR-0022: a missing row means ENABLED (fail-open) -- every organization created before
    this phase has zero feature_flags rows and must keep working unchanged."""
    org_uuid = organization_id if isinstance(organization_id, uuid.UUID) else uuid.UUID(str(organization_id))
    flag = (await db.execute(
        select(FeatureFlag).where(FeatureFlag.organization_id == org_uuid,
                                   FeatureFlag.module_key == module_key)
    )).scalar_one_or_none()
    return True if flag is None else flag.enabled
