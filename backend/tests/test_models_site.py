def test_sites_table_has_expected_columns_and_check_constraints():
    from app.models.site import Site
    cols = {c.name for c in Site.__table__.columns}
    assert {"id", "organization_id", "region_id", "name", "type", "address", "area_m2",
            "occupancy_profile", "operating_hours", "status", "authorized_demand_kw",
            "created_at", "updated_at"} <= cols
    assert Site.__table__.c.organization_id.nullable is False
    assert Site.__table__.c.area_m2.nullable is False
    constraint_names = {c.name for c in Site.__table__.constraints}
    assert "ck_sites_area_m2_positive" in constraint_names
    assert "ck_sites_authorized_demand_kw_positive" in constraint_names
