def test_meters_table_has_expected_columns_and_check_constraints():
    from app.models.meter import Meter
    cols = {c.name for c in Meter.__table__.columns}
    assert {"id", "organization_id", "site_id", "utility_account_id", "integration_id",
            "serial_number", "meter_type", "unit", "status", "created_at", "updated_at"} <= cols
    assert Meter.__table__.c.site_id.nullable is False
    constraint_names = {c.name for c in Meter.__table__.constraints}
    assert "ck_meters_meter_type" in constraint_names
    assert "ck_meters_unit" in constraint_names
