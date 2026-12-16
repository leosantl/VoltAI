"""M8-1's second reference connector. MQTT is publish/subscribe, not request/response: the
injected `client` is expected to already be subscribed and buffering incoming messages via its
own on_message callback (wired for real, with paho-mqtt, only in a later phase's actual transport
construction -- never imported here). `client.drain_messages()` returns and clears whatever has
already arrived since the last call; fetch_readings() never blocks waiting for a new message, and
every test injects a small fake client with a canned buffer -- no real broker."""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
import json
from app.integrations.base import Connector, ConnectorHealth, NormalizedReading


class MQTTConnectionError(Exception):
    """Raised by an injected client when the broker connection fails or times out."""


class MQTTAuthError(Exception):
    """Raised by an injected client when the broker rejects its configured username/password."""


class MQTTProtocolError(Exception):
    """Raised by an injected client on an unsupported/incompatible MQTT protocol version."""


class MQTTConnector(Connector):
    def __init__(self, client, topic_map: dict[str, str]):
        """`topic_map`: integrations.config['topic_map'], {"<mqtt topic>": "<external_ref>"}."""
        self._client = client
        self._topic_map = topic_map

    async def fetch_readings(self) -> list[NormalizedReading]:
        readings: list[NormalizedReading] = []
        for message in self._client.drain_messages():
            external_ref = self._topic_map.get(message["topic"])
            if external_ref is None:
                continue  # unmapped topic -- never guess which meter it belongs to
            try:
                body = json.loads(message["payload"])
                value = Decimal(str(body["value"]))
                unit = body["unit"]
            except (json.JSONDecodeError, KeyError, InvalidOperation, TypeError):
                # Not a parseable numeric reading at all (Assumption 11) -- skipped, distinct
                # from quality='suspect', which only applies to a parseable value.
                continue
            readings.append(NormalizedReading(
                external_ref=external_ref,
                ts=message.get("ts", datetime.now(timezone.utc)), value=value, unit=unit,
            ))
        return readings

    async def health_check(self) -> ConnectorHealth:
        try:
            await self._client.connect()
        except (MQTTConnectionError, TimeoutError, ConnectionError) as exc:
            return ConnectorHealth(status="down", error_code="timeout", message=str(exc))
        except MQTTAuthError as exc:
            return ConnectorHealth(status="down", error_code="auth", message=str(exc))
        except MQTTProtocolError as exc:
            return ConnectorHealth(status="down", error_code="protocol_incompatible", message=str(exc))
        return ConnectorHealth(status="healthy")
