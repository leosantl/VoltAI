def test_data_sources_table_has_expected_columns_and_type_check():
    from app.models.data_source import DataSource
    cols = {c.name for c in DataSource.__table__.columns}
    assert {"id", "organization_id", "type", "name", "integration_id",
            "created_at", "updated_at"} <= cols
    constraint_names = {c.name for c in DataSource.__table__.constraints}
    assert "ck_data_sources_type" in constraint_names
