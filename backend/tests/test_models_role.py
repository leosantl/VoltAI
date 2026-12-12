def test_roles_table_has_expected_columns():
    from app.models.role import Role
    cols = {c.name for c in Role.__table__.columns}
    assert {"id", "organization_id", "name", "is_system_role"} <= cols
    assert Role.__table__.c.organization_id.nullable is True
