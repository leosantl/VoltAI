import csv
import io
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation


@dataclass
class ParsedReading:
    meter_id: uuid.UUID
    ts: datetime
    value: Decimal
    unit: str
    reading_type: str


@dataclass
class RowError:
    row_number: int
    reason: str


@dataclass
class ParsedBatch:
    readings: list[ParsedReading] = field(default_factory=list)
    errors: list[RowError] = field(default_factory=list)


def parse_meter_readings_csv(content: bytes, meter_id_by_serial: dict[str, uuid.UUID]) -> ParsedBatch:
    batch = ParsedBatch()
    reader = csv.DictReader(io.StringIO(content.decode("utf-8")))
    for row_number, row in enumerate(reader, start=2):  # header is row 1
        serial = (row.get("meter_serial_number") or "").strip()
        meter_id = meter_id_by_serial.get(serial)
        if meter_id is None:
            batch.errors.append(RowError(row_number, f"unknown meter_serial_number: {serial!r}"))
            continue
        try:
            value = Decimal(row["value"])
        except (InvalidOperation, KeyError, TypeError):
            batch.errors.append(RowError(row_number, f"invalid value: {row.get('value')!r}"))
            continue
        try:
            ts = datetime.fromisoformat(row["ts"])
        except (KeyError, ValueError):
            batch.errors.append(RowError(row_number, f"invalid ts: {row.get('ts')!r}"))
            continue
        unit = (row.get("unit") or "kWh").strip() or "kWh"
        reading_type = (row.get("reading_type") or "interval").strip() or "interval"
        batch.readings.append(ParsedReading(
            meter_id=meter_id, ts=ts, value=value, unit=unit, reading_type=reading_type,
        ))
    return batch
