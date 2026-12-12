def test_users_table_has_expected_columns():
    from app.models.user import User
    cols = {c.name for c in User.__table__.columns}
    assert {"id", "email", "full_name", "auth_provider_subject", "mfa_enrolled",
            "status", "last_login_at"} <= cols
    assert "organization_id" not in cols  # global identity per data-model.md
