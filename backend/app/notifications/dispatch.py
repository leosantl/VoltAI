import uuid
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.notification import Notification
from app.notifications.email_sender import EmailSender


async def notify_critical(
    db: AsyncSession, email_sender: EmailSender, *, organization_id: uuid.UUID,
    user_id: uuid.UUID, user_email: str, type_: str, title: str, body: str,
    related_entity_type: str, related_entity_id: uuid.UUID,
) -> None:
    """ADR-0024: every critical notification gets an in_app row (unchanged UI behavior) PLUS an
    email-channel row whose creation unconditionally triggers the (dev-mode) email stand-in --
    independent of any per-user mute preference, which only ever affects what GET /notifications
    *displays* (Assumption 7)."""
    db.add(Notification(
        organization_id=organization_id, user_id=user_id, type=type_, severity="critical",
        title=title, body=body, related_entity_type=related_entity_type,
        related_entity_id=related_entity_id, channel="in_app", status="sent",
    ))
    email_sender.send(to=user_email, subject=title, body=body)
    db.add(Notification(
        organization_id=organization_id, user_id=user_id, type=type_, severity="critical",
        title=title, body=body, related_entity_type=related_entity_type,
        related_entity_id=related_entity_id, channel="email", status="sent",
    ))
