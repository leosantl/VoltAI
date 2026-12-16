import uuid
from datetime import date
from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.audit_log import AuditLog

router = APIRouter(tags=["audit"])


@router.get("/audit-logs")
async def list_audit_logs(
    user_id: uuid.UUID | None = Query(default=None),
    entity_type: str | None = Query(default=None),
    entity_id: uuid.UUID | None = Query(default=None),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    session: dict = Depends(require_permission("audit_logs.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(AuditLog).where(AuditLog.organization_id == organization_id)
    if user_id is not None:
        query = query.where(AuditLog.user_id == user_id)
    if entity_type is not None:
        query = query.where(AuditLog.entity_type == entity_type)
    if entity_id is not None:
        query = query.where(AuditLog.entity_id == entity_id)
    if start is not None:
        query = query.where(AuditLog.created_at >= start)
    if end is not None:
        query = query.where(AuditLog.created_at < end)
    rows = (await db.execute(query.order_by(AuditLog.created_at.desc()))).scalars().all()
    return {"audit_logs": [
        {"id": str(r.id), "organization_id": str(r.organization_id) if r.organization_id else None,
         "user_id": str(r.user_id) if r.user_id else None, "action": r.action,
         "entity_type": r.entity_type, "entity_id": str(r.entity_id),
         "created_at": r.created_at.isoformat()}
        for r in rows
    ]}
