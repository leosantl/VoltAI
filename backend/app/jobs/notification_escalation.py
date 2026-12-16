from datetime import datetime, timezone
from sqlalchemy import select
from app.analytics.notification_escalation import is_escalation_due
from app.db import tenant_scoped_session
from app.models.membership import Membership
from app.models.notification import Notification
from app.models.role import Role

ESCALATION_NOTIFICATION_TYPE = "escalation"


async def _earliest_org_admin_user_id(session, organization_id):
    role = (await session.execute(
        select(Role).where(Role.name == "org_admin", Role.organization_id.is_(None))
    )).scalar_one_or_none()
    if role is None:
        return None
    membership = (await session.execute(
        select(Membership).where(
            Membership.organization_id == organization_id, Membership.role_id == role.id,
            Membership.status == "active",
        ).order_by(Membership.joined_at.asc().nullsfirst())
    )).scalars().first()
    return membership.user_id if membership else None


async def escalate_stale_critical_notifications_for_organization(organization_id: str) -> int:
    """M9-2: walks every `critical`, still-`status='sent'` notification older than
    ESCALATION_AFTER_HOURS, flips it to `status='escalated'`/`escalated_to_user_id`, and writes a
    fresh `type='escalation'` notification addressed to that admin (ADR-0025). Idempotent by
    construction: once a row's own status flips to 'escalated' inside this run, it no longer
    matches this function's own WHERE clause on a later run."""
    now = datetime.now(timezone.utc)
    escalated_count = 0
    async for session in tenant_scoped_session(organization_id):
        admin_user_id = await _earliest_org_admin_user_id(session, organization_id)
        if admin_user_id is None:
            return 0  # nowhere to escalate to -- documented edge case (ADR-0025), skip silently.

        candidates = (await session.execute(
            select(Notification).where(
                Notification.organization_id == organization_id,
                Notification.severity == "critical", Notification.status == "sent",
            )
        )).scalars().all()
        for notif in candidates:
            if not is_escalation_due(notif.created_at, now):
                continue
            notif.status = "escalated"
            notif.escalated_to_user_id = admin_user_id
            session.add(Notification(
                organization_id=organization_id, user_id=admin_user_id,
                type=ESCALATION_NOTIFICATION_TYPE, severity="critical",
                title=f"Escalonado: {notif.title}",
                body=f"Notificação crítica sem confirmação há mais de 4h: {notif.body}",
                related_entity_type=notif.related_entity_type,
                related_entity_id=notif.related_entity_id,
                channel="in_app", status="sent",
            ))
            escalated_count += 1
        await session.commit()
    return escalated_count
