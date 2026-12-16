import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.integration import Integration

router = APIRouter(tags=["integrations"])

SUPPORTED_INTEGRATION_TYPES = ("modbus_tcp", "mqtt")  # ADR-0020's own V1 scope boundary


def _integration_to_dict(i: Integration) -> dict:
    return {
        "id": str(i.id), "organization_id": str(i.organization_id), "type": i.type,
        "name": i.name, "config": i.config, "credential_ref": i.credential_ref,
        "status": i.status,
        "last_heartbeat_at": i.last_heartbeat_at.isoformat() if i.last_heartbeat_at else None,
        "health_status": i.health_status,
    }


class CreateIntegrationRequest(BaseModel):
    type: str
    name: str
    config: dict = {}
    credential_ref: str | None = None


@router.post("/integrations", status_code=status.HTTP_201_CREATED)
async def create_integration(
    payload: CreateIntegrationRequest,
    session: dict = Depends(require_permission("integrations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    if payload.type not in SUPPORTED_INTEGRATION_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"unsupported integration type: {payload.type!r} (V1 only supports "
                   f"{SUPPORTED_INTEGRATION_TYPES!r} -- ADR-0020)")
    organization_id = uuid.UUID(session["organization_id"])
    integration = Integration(
        organization_id=organization_id, type=payload.type, name=payload.name,
        config=payload.config, credential_ref=payload.credential_ref,
        status="inactive", health_status="down",
    )
    db.add(integration)
    await db.commit()
    return _integration_to_dict(integration)


@router.get("/integrations")
async def list_integrations(
    session: dict = Depends(require_permission("integrations.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    rows = (await db.execute(
        select(Integration).where(Integration.organization_id == organization_id)
    )).scalars().all()
    if not rows:
        return {"is_empty": True, "integrations": []}
    return {"is_empty": False, "integrations": [_integration_to_dict(i) for i in rows]}


@router.get("/integrations/{integration_id}")
async def get_integration(
    integration_id: uuid.UUID,
    session: dict = Depends(require_permission("integrations.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    integration = (await db.execute(
        select(Integration).where(Integration.id == integration_id,
                                   Integration.organization_id == organization_id)
    )).scalar_one_or_none()
    if integration is None:
        raise HTTPException(status_code=404, detail="integration not found")
    return _integration_to_dict(integration)
