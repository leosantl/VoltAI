def test_regions_table_has_expected_columns():
    from app.models.region import Region
    cols = {c.name for c in Region.__table__.columns}
    assert {"id", "organization_id", "name", "parent_region_id",
            "created_at", "updated_at"} <= cols
    assert Region.__table__.c.organization_id.nullable is False
    assert Region.__table__.c.name.nullable is False
