def test_audit_logs_table_has_expected_columns_and_no_updated_at():
    from app.models.audit_log import AuditLog
    cols = {c.name for c in AuditLog.__table__.columns}
    assert {"id", "organization_id", "user_id", "action", "entity_type", "entity_id",
            "before", "after", "created_at"} <= cols
    assert "updated_at" not in cols  # per data-model.md: audit_logs never has updated_at
