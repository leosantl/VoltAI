from datetime import datetime, timezone
from decimal import Decimal
import pytest
from app.integrations.base import ConnectorError
from app.integrations.modbus_tcp import (
    ModbusAuthError, ModbusConnectionError, ModbusProtocolError, ModbusTCPConnector,
)

REGISTERS = [
    {"address": 100, "count": 1, "external_ref": "reg-100", "unit": "kWh", "scale": "0.1"},
    {"address": 200, "count": 1, "external_ref": "reg-200", "unit": "kW", "scale": "1"},
]


class FakeModbusClient:
    def __init__(self, register_values: dict[int, list[int]], connect_error: Exception | None = None):
        self._values = register_values
        self._connect_error = connect_error

    async def connect(self) -> None:
        if self._connect_error is not None:
            raise self._connect_error

    async def read_holding_registers(self, address: int, count: int) -> list[int]:
        return self._values[address]


@pytest.mark.asyncio
async def test_fetch_readings_decodes_and_scales_every_configured_register():
    client = FakeModbusClient({100: [1500], 200: [42]})
    connector = ModbusTCPConnector(client, REGISTERS)

    readings = await connector.fetch_readings()

    assert len(readings) == 2
    by_ref = {r.external_ref: r for r in readings}
    assert by_ref["reg-100"].value == Decimal("150.0")  # 1500 * 0.1
    assert by_ref["reg-100"].unit == "kWh"
    assert by_ref["reg-200"].value == Decimal("42")
    assert all(isinstance(r.ts, datetime) and r.ts.tzinfo is not None for r in readings)


@pytest.mark.asyncio
async def test_fetch_readings_raises_connector_error_timeout_on_connection_failure():
    client = FakeModbusClient({}, connect_error=None)

    async def _raise_connection_error(address, count):
        raise ModbusConnectionError("no response within 5s")
    client.read_holding_registers = _raise_connection_error

    connector = ModbusTCPConnector(client, REGISTERS)
    with pytest.raises(ConnectorError) as exc_info:
        await connector.fetch_readings()
    assert exc_info.value.code == "timeout"


@pytest.mark.asyncio
async def test_health_check_is_healthy_when_connect_succeeds():
    connector = ModbusTCPConnector(FakeModbusClient({}), REGISTERS)
    health = await connector.health_check()
    assert health.status == "healthy"


@pytest.mark.asyncio
async def test_health_check_reports_timeout_specifically():
    connector = ModbusTCPConnector(
        FakeModbusClient({}, connect_error=ModbusConnectionError("sem resposta em 5s")), REGISTERS)
    health = await connector.health_check()
    assert health.status == "down"
    assert health.error_code == "timeout"


@pytest.mark.asyncio
async def test_health_check_reports_auth_specifically():
    connector = ModbusTCPConnector(
        FakeModbusClient({}, connect_error=ModbusAuthError("unit id rejeitado")), REGISTERS)
    health = await connector.health_check()
    assert health.status == "down"
    assert health.error_code == "auth"


@pytest.mark.asyncio
async def test_health_check_reports_protocol_incompatible_specifically():
    connector = ModbusTCPConnector(
        FakeModbusClient({}, connect_error=ModbusProtocolError("firmware incompatível")), REGISTERS)
    health = await connector.health_check()
    assert health.status == "down"
    assert health.error_code == "protocol_incompatible"
