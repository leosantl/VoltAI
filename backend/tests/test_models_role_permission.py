def test_role_permissions_table_has_composite_key():
    from app.models.role_permission import RolePermission
    pk_cols = {c.name for c in RolePermission.__table__.primary_key.columns}
    assert pk_cols == {"role_id", "permission_id"}
