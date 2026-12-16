"""M8-1's first reference connector. `client` is injected (constructor param) and must provide
`async connect()` and `async read_holding_registers(address: int, count: int) -> list[int]`;
every test here injects a small fake class -- never pymodbus's own ModbusTcpClient, never a real
device or network socket. `pymodbus` (backend/requirements.txt) is reserved for the *real* client
construction in app/jobs/integration_polling.py's eventual real-transport wiring (Assumption 9);
this module never imports it."""
from datetime import datetime, timezone
from decimal import Decimal
from app.integrations.base import Connector, ConnectorError, ConnectorHealth, NormalizedReading


class ModbusConnectionError(Exception):
    """Raised by an injected client when the TCP connection itself fails or times out."""


class ModbusAuthError(Exception):
    """Raised by an injected client when the device rejects its configured unit id/credentials."""


class ModbusProtocolError(Exception):
    """Raised by an injected client when the device's response is not valid Modbus (incompatible
    firmware/protocol version)."""


def _decode_registers(raw_values: list[int], scale: str) -> Decimal:
    raw_int = int("".join(f"{v:04x}" for v in raw_values), 16)
    return Decimal(raw_int) * Decimal(scale)


class ModbusTCPConnector(Connector):
    def __init__(self, client, registers: list[dict]):
        """`registers`: integrations.config['registers'], each
        {"address": int, "count": int, "external_ref": str, "unit": str, "scale": "<decimal>"}."""
        self._client = client
        self._registers = registers

    async def fetch_readings(self) -> list[NormalizedReading]:
        now = datetime.now(timezone.utc)
        readings: list[NormalizedReading] = []
        for reg in self._registers:
            try:
                raw_values = await self._client.read_holding_registers(
                    reg["address"], reg["count"])
            except (ModbusConnectionError, TimeoutError, ConnectionError) as exc:
                raise ConnectorError("timeout", str(exc)) from exc
            except ModbusAuthError as exc:
                raise ConnectorError("auth", str(exc)) from exc
            except ModbusProtocolError as exc:
                raise ConnectorError("protocol_incompatible", str(exc)) from exc
            value = _decode_registers(raw_values, reg.get("scale", "1"))
            readings.append(NormalizedReading(
                external_ref=reg["external_ref"], ts=now, value=value, unit=reg["unit"]))
        return readings

    async def health_check(self) -> ConnectorHealth:
        try:
            await self._client.connect()
        except (ModbusConnectionError, TimeoutError, ConnectionError) as exc:
            return ConnectorHealth(status="down", error_code="timeout", message=str(exc))
        except ModbusAuthError as exc:
            return ConnectorHealth(status="down", error_code="auth", message=str(exc))
        except ModbusProtocolError as exc:
            return ConnectorHealth(status="down", error_code="protocol_incompatible", message=str(exc))
        return ConnectorHealth(status="healthy")
