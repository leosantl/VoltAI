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


def test_unknown_meter_serial_is_a_row_error_not_a_crash():
    from app.ingestion.csv_parser import parse_meter_readings_csv
    known_meter_id = uuid.uuid4()
    csv_bytes = (
        "meter_serial_number,ts,value,unit,reading_type\n"
        "SN-UNKNOWN,2026-01-01T00:00:00,10,kWh,interval\n"
        "SN-KNOWN,2026-01-01T01:00:00,20,kWh,interval\n"
    ).encode("utf-8")
    result = parse_meter_readings_csv(csv_bytes, {"SN-KNOWN": known_meter_id})
    assert len(result.readings) == 1
    assert result.readings[0].meter_id == known_meter_id
    assert len(result.errors) == 1
    assert result.errors[0].row_number == 2
    assert "SN-UNKNOWN" in result.errors[0].reason


def test_non_numeric_value_is_a_row_error():
    from app.ingestion.csv_parser import parse_meter_readings_csv
    import uuid
    meter_id = uuid.uuid4()
    csv_bytes = (
        "meter_serial_number,ts,value,unit,reading_type\n"
        "SN-1,2026-01-01T00:00:00,not-a-number,kWh,interval\n"
    ).encode("utf-8")
    result = parse_meter_readings_csv(csv_bytes, {"SN-1": meter_id})
    assert result.readings == []
    assert len(result.errors) == 1
    assert "invalid value" in result.errors[0].reason


def test_unparsable_timestamp_is_a_row_error():
    from app.ingestion.csv_parser import parse_meter_readings_csv
    import uuid
    meter_id = uuid.uuid4()
    csv_bytes = (
        "meter_serial_number,ts,value,unit,reading_type\n"
        "SN-1,not-a-date,10,kWh,interval\n"
    ).encode("utf-8")
    result = parse_meter_readings_csv(csv_bytes, {"SN-1": meter_id})
    assert result.readings == []
    assert len(result.errors) == 1
    assert "invalid ts" in result.errors[0].reason
