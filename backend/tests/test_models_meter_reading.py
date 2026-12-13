def test_meter_readings_table_has_expected_columns_checks_and_index():
    from app.models.meter_reading import MeterReading
    cols = {c.name for c in MeterReading.__table__.columns}
    assert {"id", "organization_id", "meter_id", "ts", "value", "unit", "reading_type",
            "quality", "data_source_id", "ingestion_batch_id", "created_at", "updated_at"} <= cols
    assert MeterReading.__table__.c.meter_id.nullable is False
    assert MeterReading.__table__.c.value.nullable is False
    constraint_names = {c.name for c in MeterReading.__table__.constraints}
    assert "ck_meter_readings_reading_type" in constraint_names
    assert "ck_meter_readings_quality" in constraint_names
    index_names = {ix.name for ix in MeterReading.__table__.indexes}
    assert "ix_meter_readings_meter_id_ts" in index_names
