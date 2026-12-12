def test_organizations_table_has_expected_columns():
    from app.models.organization import Organization
    cols = {c.name for c in Organization.__table__.columns}
    assert {"id", "name", "legal_id", "sector", "status", "timezone",
            "created_at", "updated_at"} <= cols
    assert "organization_id" not in cols  # root of isolation, per data-model.md
