"""ADR-0028: deletes meter_readings/notifications rows older than the organization's own
retention_policy. audit_logs/baselines are never touched here -- both are append-only at the
database level (REVOKE DELETE + a rejecting trigger), so a DELETE against either would raise, not
silently no-op; this job's own scope boundary matches what the database would even allow."""
from datetime import datetime, timezone
from sqlalchemy import delete, select
from app.analytics.retention_policy import resolve_retention_cutoffs
from app.db import tenant_scoped_session
from app.models.meter_reading import MeterReading
from app.models.notification import Notification
from app.models.organization import Organization


async def enforce_retention_for_organization(organization_id: str) -> dict[str, int]:
    deleted = {"meter_readings": 0, "notifications": 0}
    now = datetime.now(timezone.utc)
    async for session in tenant_scoped_session(organization_id):
        org = (await session.execute(
            select(Organization).where(Organization.id == organization_id))).scalar_one()
        cutoffs = resolve_retention_cutoffs(org.retention_policy or {}, now)

        if cutoffs["meter_readings_days"] is not None:
            result = await session.execute(
                delete(MeterReading).where(
                    MeterReading.organization_id == organization_id,
                    MeterReading.ts < cutoffs["meter_readings_days"],
                )
            )
            deleted["meter_readings"] = result.rowcount or 0

        if cutoffs["notifications_days"] is not None:
            result = await session.execute(
                delete(Notification).where(
                    Notification.organization_id == organization_id,
                    Notification.created_at < cutoffs["notifications_days"],
                )
            )
            deleted["notifications"] = result.rowcount or 0

        await session.commit()
    return deleted
