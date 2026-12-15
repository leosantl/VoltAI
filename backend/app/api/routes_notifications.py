import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.notification import Notification

router = APIRouter(tags=["notifications"])


def _notification_to_dict(n: Notification) -> dict:
    return {
        "id": str(n.id), "organization_id": str(n.organization_id), "user_id": str(n.user_id),
        "type": n.type, "severity": n.severity, "title": n.title, "body": n.body,
        "related_entity_type": n.related_entity_type,
        "related_entity_id": str(n.related_entity_id) if n.related_entity_id else None,
        "channel": n.channel, "status": n.status,
        "acknowledged_at": n.acknowledged_at.isoformat() if n.acknowledged_at else None,
    }


@router.get("/notifications")
async def list_notifications(
    status_filter: str | None = Query(default=None, alias="status"),
    session: dict = Depends(require_permission("notifications.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    user_id = uuid.UUID(session["user_id"])
    query = select(Notification).where(
        Notification.organization_id == organization_id, Notification.user_id == user_id)
    if status_filter is not None:
        query = query.where(Notification.status == status_filter)
    rows = (await db.execute(query.order_by(Notification.created_at.desc()))).scalars().all()
    if not rows:
        return {"is_empty": True, "notifications": []}
    return {"is_empty": False, "notifications": [_notification_to_dict(n) for n in rows]}


@router.post("/notifications/{notification_id}/acknowledge")
async def acknowledge_notification(
    notification_id: uuid.UUID,
    session: dict = Depends(require_permission("notifications.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    user_id = uuid.UUID(session["user_id"])
    notification = (await db.execute(
        select(Notification).where(
            Notification.id == notification_id, Notification.organization_id == organization_id,
            Notification.user_id == user_id,
        )
    )).scalar_one_or_none()
    if notification is None:
        raise HTTPException(status_code=404, detail="notification not found")
    notification.status = "acknowledged"
    if notification.acknowledged_at is None:
        notification.acknowledged_at = datetime.now(timezone.utc)
    await db.commit()
    return _notification_to_dict(notification)
