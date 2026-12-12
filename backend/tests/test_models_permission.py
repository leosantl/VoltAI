def test_permissions_table_has_expected_columns():
    from app.models.permission import Permission
    cols = {c.name for c in Permission.__table__.columns}
    assert {"id", "code"} <= cols
    assert "organization_id" not in cols
