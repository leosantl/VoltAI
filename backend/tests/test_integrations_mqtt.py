import json
from datetime import datetime, timezone
from decimal import Decimal
import pytest
from app.integrations.mqtt import MQTTAuthError, MQTTConnectionError, MQTTConnector, MQTTProtocolError

TOPIC_MAP = {"planta/subestacao/medidor1": "reg-100", "planta/subestacao/medidor2": "reg-200"}


class FakeMQTTClient:
    def __init__(self, messages: list[dict] | None = None, connect_error: Exception | None = None):
        self._messages = messages or []
        self._connect_error = connect_error

    async def connect(self) -> None:
        if self._connect_error is not None:
            raise self._connect_error

    def drain_messages(self) -> list[dict]:
        messages, self._messages = self._messages, []
        return messages


@pytest.mark.asyncio
async def test_fetch_readings_maps_each_mapped_topic_to_its_external_ref():
    messages = [
        {"topic": "planta/subestacao/medidor1",
         "payload": json.dumps({"value": "150.000", "unit": "kWh"}),
         "ts": datetime(2026, 12, 1, tzinfo=timezone.utc)},
    ]
    connector = MQTTConnector(FakeMQTTClient(messages), TOPIC_MAP)

    readings = await connector.fetch_readings()

    assert len(readings) == 1
    assert readings[0].external_ref == "reg-100"
    assert readings[0].value == Decimal("150.000")
    assert readings[0].unit == "kWh"


@pytest.mark.asyncio
async def test_fetch_readings_skips_a_message_on_an_unmapped_topic():
    messages = [{"topic": "planta/outro/medidor", "payload": json.dumps({"value": "1", "unit": "kWh"})}]
    connector = MQTTConnector(FakeMQTTClient(messages), TOPIC_MAP)
    readings = await connector.fetch_readings()
    assert readings == []


@pytest.mark.asyncio
async def test_fetch_readings_skips_a_malformed_payload_without_raising():
    messages = [{"topic": "planta/subestacao/medidor1", "payload": "not json at all"}]
    connector = MQTTConnector(FakeMQTTClient(messages), TOPIC_MAP)
    readings = await connector.fetch_readings()
    assert readings == []


@pytest.mark.asyncio
async def test_health_check_reports_auth_specifically():
    connector = MQTTConnector(
        FakeMQTTClient(connect_error=MQTTAuthError("usuário/senha rejeitados")), TOPIC_MAP)
    health = await connector.health_check()
    assert health.status == "down"
    assert health.error_code == "auth"


@pytest.mark.asyncio
async def test_health_check_reports_protocol_incompatible_specifically():
    connector = MQTTConnector(
        FakeMQTTClient(connect_error=MQTTProtocolError("versão MQTT não suportada")), TOPIC_MAP)
    health = await connector.health_check()
    assert health.status == "down"
    assert health.error_code == "protocol_incompatible"


@pytest.mark.asyncio
async def test_health_check_is_healthy_when_connect_succeeds():
    connector = MQTTConnector(FakeMQTTClient(), TOPIC_MAP)
    health = await connector.health_check()
    assert health.status == "healthy"
