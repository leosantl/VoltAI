import json
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import pytest
from sqlalchemy import select, text
from app.db import tenant_scoped_session
from app.integrations.base import ConnectorError, ConnectorHealth, NormalizedReading
from app.jobs.integration_polling import poll_integrations_for_organization
from app.models.notification import Notification


class FakeConnector:
    def __init__(self, readings=None, raises: ConnectorError | None = None):
        self._readings = readings or []
        self._raises = raises

    async def fetch_readings(self):
        if self._raises is not None:
            raise self._raises
        return self._readings

    async def health_check(self):
        return ConnectorHealth(status="healthy")


async def _setup_active_integration(suspect_value: Decimal | None = None) -> dict:
    async for session in tenant_scoped_session(None):
        org_id = (await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Polling Job Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        await session.commit()
    org_id = str(org_id)
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Polling Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        integration_id = (await session.execute(text(
            "INSERT INTO integrations (organization_id, type, name, status) "
            "VALUES (:o, 'modbus_tcp', 'Gateway Teste', 'active') RETURNING id"),
            {"o": org_id})).scalar()
        meter_id = (await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, unit, integration_id) "
            "VALUES (:o, :si, 'SN-POLL', 'kWh', :i) RETURNING id"),
            {"o": org_id, "si": site_id, "i": integration_id})).scalar()
        await session.execute(text("UPDATE integrations SET config = CAST(:c AS jsonb) WHERE id = :i"), {
            "c": json.dumps({"meter_map": {"reg-100": str(meter_id)}}), "i": integration_id})
        admin_user_id = (await session.execute(text(
            f"INSERT INTO users (email) VALUES ('polling-admin-{uuid.uuid4()}@test.local') "
            "RETURNING id"))).scalar()
        org_admin_role_id = (await session.execute(text(
            "SELECT id FROM roles WHERE name = 'org_admin' AND organization_id IS NULL"
        ))).scalar()
        await session.execute(text(
            "INSERT INTO memberships (organization_id, user_id, role_id, status) "
            "VALUES (:o, :u, :r, 'active')"),
            {"o": org_id, "u": admin_user_id, "r": org_admin_role_id})
        await session.commit()
    return {"org_id": org_id, "meter_id": str(meter_id), "integration_id": str(integration_id)}


@pytest.mark.asyncio
async def test_job_writes_a_good_reading_updates_heartbeat_and_health_status():
    ctx = await _setup_active_integration()
    now = datetime.now(timezone.utc)
    reading = NormalizedReading(external_ref="reg-100", ts=now, value=Decimal("150.000"), unit="kWh")

    result = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([reading]))

    assert result == {"polled": 1, "readings_written": 1, "notifications_created": 0}
    async for session in tenant_scoped_session(ctx["org_id"]):
        row = (await session.execute(text(
            "SELECT value, quality FROM meter_readings WHERE meter_id = :m"),
            {"m": ctx["meter_id"]})).one()
        integ = (await session.execute(text(
            "SELECT health_status, last_heartbeat_at FROM integrations WHERE id = :i"),
            {"i": ctx["integration_id"]})).one()
    assert row.value == Decimal("150.000")
    assert row.quality == "good"
    assert integ.health_status == "healthy"
    assert integ.last_heartbeat_at is not None


@pytest.mark.asyncio
async def test_job_marks_an_out_of_range_value_suspect_never_drops_it():
    ctx = await _setup_active_integration()
    now = datetime.now(timezone.utc)
    reading = NormalizedReading(external_ref="reg-100", ts=now, value=Decimal("999999.000"), unit="kWh")

    result = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([reading]))

    assert result["readings_written"] == 1
    async for session in tenant_scoped_session(ctx["org_id"]):
        row = (await session.execute(text(
            "SELECT quality FROM meter_readings WHERE meter_id = :m"), {"m": ctx["meter_id"]})).one()
    assert row.quality == "suspect"


@pytest.mark.asyncio
async def test_job_skips_a_reading_for_an_unmapped_external_ref():
    ctx = await _setup_active_integration()
    now = datetime.now(timezone.utc)
    reading = NormalizedReading(external_ref="reg-UNMAPPED", ts=now, value=Decimal("1"), unit="kWh")

    result = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([reading]))

    assert result["readings_written"] == 0


@pytest.mark.asyncio
async def test_job_treats_a_failed_poll_as_zero_readings_not_an_immediate_down_flip():
    ctx = await _setup_active_integration()
    err = ConnectorError("timeout", "sem resposta em 5s")

    result = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector(raises=err))

    assert result["readings_written"] == 0
    async for session in tenant_scoped_session(ctx["org_id"]):
        integ = (await session.execute(text(
            "SELECT health_status FROM integrations WHERE id = :i"),
            {"i": ctx["integration_id"]})).one()
    # Never heartbeated -> is_integration_stale(None, now) is True -> 'down', but via the
    # staleness check, not as a direct reaction to the ConnectorError itself.
    assert integ.health_status == "down"


@pytest.mark.asyncio
async def test_job_creates_an_integration_down_notification_for_a_never_heartbeated_integration():
    ctx = await _setup_active_integration()

    result = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([]))

    assert result["notifications_created"] == 1
    async for session in tenant_scoped_session(ctx["org_id"]):
        # notify_critical (Task 32/ADR-0024) now writes one in_app row AND one email row per
        # recipient for every critical notification -- query the in_app row specifically, since
        # that is the one the rest of this assertion (and the UI) cares about.
        notif = (await session.execute(text(
            "SELECT type, severity, status FROM notifications "
            "WHERE related_entity_id = :i AND channel = 'in_app'"),
            {"i": ctx["integration_id"]})).one()
    assert notif.type == "integration_down"
    assert notif.severity == "critical"
    assert notif.status == "sent"


@pytest.mark.asyncio
async def test_job_never_duplicates_an_unacknowledged_integration_down_notification():
    ctx = await _setup_active_integration()

    first = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([]))
    second = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([]))

    assert first["notifications_created"] == 1
    assert second["notifications_created"] == 0  # still down, but already notified & unacked


@pytest.mark.asyncio
async def test_job_notifies_again_once_the_prior_notification_is_acknowledged():
    ctx = await _setup_active_integration()
    await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([]))

    async for session in tenant_scoped_session(ctx["org_id"]):
        await session.execute(text(
            "UPDATE notifications SET status = 'acknowledged' WHERE related_entity_id = :i"),
            {"i": ctx["integration_id"]})
        await session.commit()

    second = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([]))
    assert second["notifications_created"] == 1


@pytest.mark.asyncio
async def test_job_ignores_an_inactive_integration_entirely():
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Polling Inactive Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    async for session in tenant_scoped_session(org_id):
        await session.execute(text(
            "INSERT INTO integrations (organization_id, type, name, status) "
            "VALUES (:o, 'mqtt', 'Inativo', 'inactive')"), {"o": org_id})
        await session.commit()

    result = await poll_integrations_for_organization(
        org_id, connector_factory=lambda integration: FakeConnector([]))
    assert result == {"polled": 0, "readings_written": 0, "notifications_created": 0}


@pytest.mark.asyncio
async def test_integration_down_notification_also_gets_an_email_row(monkeypatch):
    from app.jobs import integration_polling
    from app.notifications.email_sender import LogEmailSender

    sender = LogEmailSender()
    monkeypatch.setattr(integration_polling, "_email_sender", sender)

    ctx = await _setup_active_integration()
    result = await poll_integrations_for_organization(
        ctx["org_id"], connector_factory=lambda integration: FakeConnector([]))
    assert result["notifications_created"] == 1

    async for session in tenant_scoped_session(ctx["org_id"]):
        rows = (await session.execute(
            select(Notification).where(Notification.type == "integration_down")
        )).scalars().all()
    channels = {r.channel for r in rows}
    assert channels == {"in_app", "email"}
    assert len(sender.sent) >= 1
