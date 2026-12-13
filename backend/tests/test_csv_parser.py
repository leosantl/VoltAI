import uuid
from decimal import Decimal


def test_parses_valid_rows_into_readings():
    from app.ingestion.csv_parser import parse_meter_readings_csv
    meter_id = uuid.uuid4()
    csv_bytes = (
        "meter_serial_number,ts,value,unit,reading_type\n"
        f"SN-1,2026-01-01T00:00:00,123.456,kWh,interval\n"
    ).encode("utf-8")
    result = parse_meter_readings_csv(csv_bytes, {"SN-1": meter_id})
    assert len(result.readings) == 1
    assert result.errors == []
    reading = result.readings[0]
    assert reading.meter_id == meter_id
    assert reading.value == Decimal("123.456")
    assert reading.unit == "kWh"
    assert reading.reading_type == "interval"
