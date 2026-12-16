from app.integrations.base import Connector
from app.integrations.modbus_tcp import ModbusTCPConnector
from app.integrations.mqtt import MQTTConnector
from app.models.integration import Integration


def build_connector(integration: Integration, client) -> Connector:
    """Factory: the real caller (a future real-transport wiring) passes a real pymodbus/
    paho-mqtt-backed client; every test either bypasses this entirely with its own
    `connector_factory` override (preferred, see `poll_integrations_for_organization` in
    app/jobs/integration_polling.py) or passes a fake client here. This function itself never
    constructs a network client. Shared between app/jobs/integration_polling.py (the real job)
    and app/api/routes_integrations.py (the test-connection/activate routes) -- both needed the
    exact same type dispatch, so it lives here once rather than twice."""
    if integration.type == "modbus_tcp":
        return ModbusTCPConnector(client, integration.config.get("registers", []))
    if integration.type == "mqtt":
        return MQTTConnector(client, integration.config.get("topic_map", {}))
    raise ValueError(f"unsupported integration type: {integration.type!r}")
