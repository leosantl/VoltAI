"""M8-3: for every `active` integration, drive its connector (via an injected
`connector_factory`, never a real network client constructed here), validate each value's
quality (Task 8), map external_ref -> meter_id via integrations.config['meter_map'] (unmapped
external_refs are skipped -- never guess), write meter_readings, and update
last_heartbeat_at/health_status. If the integration is stale (Task 12/ADR-0021), create exactly
one open `integration_down` Notification per still-down integration -- the explicit dedup check
ADR-0021 documents, not a pure state-transition guard."""
from datetime import datetime, timezone
from sqlalchemy import select
from app.analytics.heartbeat import is_integration_stale
from app.analytics.reading_validation import validate_reading_quality
from app.db import tenant_scoped_session
from app.integrations.base import Connector, ConnectorError
from app.integrations.modbus_tcp import ModbusTCPConnector
from app.integrations.mqtt import MQTTConnector
from app.models.integration import Integration
from app.models.membership import Membership
from app.models.meter_reading import MeterReading
from app.models.notification import Notification
from app.models.role import Role

INTEGRATION_DOWN_NOTIFICATION_TYPE = "integration_down"


def build_connector(integration: Integration, client) -> Connector:
    """Factory: the real caller (a future real-transport wiring) passes a real pymodbus/
    paho-mqtt-backed client; every test either bypasses this entirely with its own
    `connector_factory` override (preferred, see `poll_integrations_for_organization` below) or
    passes a fake client here. This function itself never constructs a network client."""
    if integration.type == "modbus_tcp":
        return ModbusTCPConnector(client, integration.config.get("registers", []))
    if integration.type == "mqtt":
        return MQTTConnector(client, integration.config.get("topic_map", {}))
    raise ValueError(f"unsupported integration type: {integration.type!r}")


async def _org_admin_user_ids(session, organization_id) -> list:
    """Assumption 4: `integrations` has no owner_user_id column, so the recipient population is
    every active org_admin membership -- the same population integrations.manage is restricted
    to (Assumption 6)."""
    rows = (await session.execute(
        select(Membership.user_id)
        .join(Role, Role.id == Membership.role_id)
        .where(Membership.organization_id == organization_id, Role.name == "org_admin",
               Membership.status == "active")
    )).scalars().all()
    return rows


async def _notify_integration_down(session, integration: Integration) -> bool:
    """Returns True iff a new notification was actually created (ADR-0021's explicit dedup
    check: skip if an unacknowledged one already exists for this exact integration)."""
    existing = (await session.execute(
        select(Notification.id).where(
            Notification.organization_id == integration.organization_id,
            Notification.type == INTEGRATION_DOWN_NOTIFICATION_TYPE,
            Notification.related_entity_id == integration.id,
            Notification.status == "sent",
        )
    )).first()
    if existing is not None:
        return False
    recipients = await _org_admin_user_ids(session, integration.organization_id)
    for user_id in recipients:
        session.add(Notification(
            organization_id=integration.organization_id, user_id=user_id,
            type=INTEGRATION_DOWN_NOTIFICATION_TYPE, severity="critical",
            title="Integração sem comunicação",
            body=f"A integração '{integration.name}' está sem leituras há mais que o intervalo "
                 f"esperado.",
            related_entity_type="integrations", related_entity_id=integration.id,
            channel="in_app", status="sent",
        ))
    return True


async def poll_integrations_for_organization(
    organization_id: str, connector_factory,
) -> dict:
    """`connector_factory(integration) -> Connector`: returns the already-constructed connector
    for one integration -- real wiring would build one via `build_connector` + a real client;
    every test passes a factory returning a `FakeConnector`. Returns a summary dict
    {"polled": int, "readings_written": int, "notifications_created": int} for the CLI wrapper to
    print."""
    now = datetime.now(timezone.utc)
    polled = readings_written = notifications_created = 0
    async for session in tenant_scoped_session(organization_id):
        integrations = (await session.execute(
            select(Integration).where(
                Integration.organization_id == organization_id, Integration.status == "active")
        )).scalars().all()
        for integration in integrations:
            polled += 1
            meter_map = integration.config.get("meter_map", {})
            connector = connector_factory(integration)
            try:
                readings = await connector.fetch_readings()
            except ConnectorError:
                # A failed poll is "zero readings this cycle" -- it never by itself flips
                # health_status (Assumption 10); only sustained staleness, below, does.
                readings = []

            for reading in readings:
                meter_id = meter_map.get(reading.external_ref)
                if meter_id is None:
                    continue  # unmapped external_ref -- never guess which meter it belongs to
                quality = validate_reading_quality(reading.value, reading.unit)
                session.add(MeterReading(
                    organization_id=organization_id, meter_id=meter_id, ts=reading.ts,
                    value=reading.value, unit=reading.unit, reading_type=reading.reading_type,
                    quality=quality,
                ))
                readings_written += 1
            if readings:
                integration.last_heartbeat_at = now

            if is_integration_stale(integration.last_heartbeat_at, now):
                integration.health_status = "down"
                if await _notify_integration_down(session, integration):
                    notifications_created += 1
            else:
                integration.health_status = "healthy"
        await session.commit()
    return {
        "polled": polled, "readings_written": readings_written,
        "notifications_created": notifications_created,
    }
