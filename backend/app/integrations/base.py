"""M8-1: the one common interface every IoT connector implements (architecture.md section 8).
V1 is read-only only -- no connector in this codebase ever sends a command to a device (the
security restriction named in the prompt mestre, sections 9/12). A connector itself never
persists anything; app/jobs/integration_polling.py is the only code in this phase that writes to
`meter_readings`, and it is the ONLY table any connector's output is ever written to -- never a
financial table."""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

# The four specific error reasons test-connection (Task 18) must distinguish -- "nunca um erro
# genérico" (Jornada 6 step 2 / M8-2's own acceptance criterion).
CONNECTOR_ERROR_CODES = ("timeout", "auth", "protocol_incompatible", "invalid_credential")


class ConnectorError(Exception):
    """Raised by health_check()/fetch_readings() with one of CONNECTOR_ERROR_CODES -- the route
    layer (Tasks 18-19) reads `.code`/`.message` to return a specific, never-generic error body."""

    def __init__(self, code: str, message: str):
        if code not in CONNECTOR_ERROR_CODES:
            raise ValueError(f"unknown connector error code: {code!r}")
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}")


@dataclass
class NormalizedReading:
    """One reading, already normalized to this codebase's own meter_readings shape, before
    quality validation (Task 8) or the external_ref -> meter_id lookup (Task 14) happen.
    `external_ref` is the connector-specific raw identifier (a Modbus register address, an MQTT
    topic) -- the caller maps it to a real meter_id via integrations.config['meter_map'], never
    assumed here."""
    external_ref: str
    ts: datetime
    value: Decimal
    unit: str
    reading_type: str = "interval"


@dataclass
class ConnectorHealth:
    status: str  # "healthy" | "degraded" | "down" -- mirrors integrations.health_status's enum
    error_code: str | None = None  # one of CONNECTOR_ERROR_CODES, only when status != "healthy"
    message: str = ""


class Connector(ABC):
    """architecture.md section 8's own interface, verbatim. Every concrete connector (Tasks 10/11)
    accepts an injected client/transport in its constructor -- never constructs a real
    socket/MQTT client itself -- so tests never need a real Modbus device or MQTT broker (this
    plan's own explicit constraint: no hardware/network access in this execution environment or
    in CI)."""

    @abstractmethod
    async def fetch_readings(self) -> list[NormalizedReading]:
        ...

    @abstractmethod
    async def health_check(self) -> ConnectorHealth:
        ...
