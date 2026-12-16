import uuid
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import select, update
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.jobs.notification_escalation import escalate_stale_critical_notifications_for_organization
from app.models.membership import Membership
from app.models.notification import Notification
from app.models.organization import Organization
from app.models.role import Role
from app.models.user import User


async def _org_admin_setup(suffix):
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Escalation Org {suffix}")
        session.add(org)
        await session.flush()
        role = (await session.execute(
            select(Role).where(Role.name == "org_admin", Role.organization_id.is_(None))
        )).scalar_one()
        recipient = User(email=f"escalation-recipient-{suffix}@test.local")
        admin = User(email=f"escalation-admin-{suffix}@test.local")
        session.add_all([recipient, admin])
        await session.flush()
        session.add(Membership(organization_id=org.id, user_id=admin.id, role_id=role.id,
                                status="active"))
        await session.commit()
        return org.id, recipient.id, admin.id


@pytest.mark.asyncio
async def test_a_stale_critical_notification_escalates_to_an_org_admin():
    suffix = uuid.uuid4()
    org_id, recipient_id, admin_id = await _org_admin_setup(suffix)
    stale_created_at = datetime.now(timezone.utc) - timedelta(hours=5)

    async for session in tenant_scoped_session(str(org_id)):
        notif = Notification(
            organization_id=org_id, user_id=recipient_id, type="integration_down",
            severity="critical", title="t", body="b", channel="in_app", status="sent",
        )
        session.add(notif)
        await session.flush()
        await session.execute(
            update(Notification).where(Notification.id == notif.id)
            .values(created_at=stale_created_at))
        await session.commit()
        notif_id = notif.id

    escalated = await escalate_stale_critical_notifications_for_organization(str(org_id))
    assert escalated == 1

    async for session in tenant_scoped_session(str(org_id)):
        original = (await session.execute(
            select(Notification).where(Notification.id == notif_id))).scalar_one()
        assert original.status == "escalated"
        assert original.escalated_to_user_id == admin_id

        escalation_rows = (await session.execute(
            select(Notification).where(Notification.type == "escalation",
                                        Notification.user_id == admin_id))).scalars().all()
        assert len(escalation_rows) == 1


@pytest.mark.asyncio
async def test_a_fresh_critical_notification_does_not_escalate():
    suffix = uuid.uuid4()
    org_id, recipient_id, _ = await _org_admin_setup(suffix)
    async for session in tenant_scoped_session(str(org_id)):
        session.add(Notification(
            organization_id=org_id, user_id=recipient_id, type="integration_down",
            severity="critical", title="t", body="b", channel="in_app", status="sent",
        ))
        await session.commit()

    escalated = await escalate_stale_critical_notifications_for_organization(str(org_id))
    assert escalated == 0


@pytest.mark.asyncio
async def test_escalation_is_idempotent_across_runs():
    suffix = uuid.uuid4()
    org_id, recipient_id, _ = await _org_admin_setup(suffix)
    stale_created_at = datetime.now(timezone.utc) - timedelta(hours=5)
    async for session in tenant_scoped_session(str(org_id)):
        notif = Notification(
            organization_id=org_id, user_id=recipient_id, type="integration_down",
            severity="critical", title="t", body="b", channel="in_app", status="sent",
        )
        session.add(notif)
        await session.flush()
        await session.execute(
            update(Notification).where(Notification.id == notif.id)
            .values(created_at=stale_created_at))
        await session.commit()

    first = await escalate_stale_critical_notifications_for_organization(str(org_id))
    second = await escalate_stale_critical_notifications_for_organization(str(org_id))
    assert first == 1
    assert second == 0  # already 'escalated', no longer matches WHERE status='sent'
