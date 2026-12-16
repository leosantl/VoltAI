import uuid
import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.models.notification import Notification
from app.models.organization import Organization
from app.models.user import User
from app.notifications.dispatch import notify_critical
from app.notifications.email_sender import LogEmailSender


@pytest.mark.asyncio
async def test_notify_critical_writes_an_in_app_row_and_an_email_row_and_sends_the_stub():
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"NotifyCritical {uuid.uuid4()}")
        session.add(org)
        await session.flush()
        user = User(email=f"notify-critical-{uuid.uuid4()}@test.local")
        session.add(user)
        await session.commit()
        org_id, user_id = org.id, user.id

    sender = LogEmailSender()
    related_id = uuid.uuid4()
    async for db in tenant_scoped_session(str(org_id)):
        await notify_critical(
            db, email_sender=sender, organization_id=org_id, user_id=user_id,
            user_email="notify-critical-recipient@test.local",
            type_="integration_down", title="Integração sem comunicação", body="...",
            related_entity_type="integrations", related_entity_id=related_id,
        )
        await db.commit()

    async for db in tenant_scoped_session(str(org_id)):
        rows = (await db.execute(
            select(Notification).where(Notification.related_entity_id == related_id)
        )).scalars().all()
    channels = {r.channel for r in rows}
    assert channels == {"in_app", "email"}
    assert all(r.severity == "critical" for r in rows)
    assert len(sender.sent) == 1
    assert sender.sent[0]["to"] == "notify-critical-recipient@test.local"
