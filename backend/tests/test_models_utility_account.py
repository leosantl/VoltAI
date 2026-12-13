def test_utility_accounts_table_has_expected_columns_and_check_constraint():
    from app.models.utility_account import UtilityAccount
    cols = {c.name for c in UtilityAccount.__table__.columns}
    assert {"id", "organization_id", "site_id", "utility_provider_name", "account_number",
            "commodity", "status", "created_at", "updated_at"} <= cols
    assert UtilityAccount.__table__.c.site_id.nullable is False
    constraint_names = {c.name for c in UtilityAccount.__table__.constraints}
    assert "ck_utility_accounts_commodity" in constraint_names
