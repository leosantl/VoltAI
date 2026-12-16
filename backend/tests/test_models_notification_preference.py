def test_notification_preference_table_has_expected_columns_and_constraints():
    from app.models.notification_preference import NotificationPreference
    cols = {c.name for c in NotificationPreference.__table__.columns}
    assert {"id", "organization_id", "user_id", "muted_severities",
            "created_at", "updated_at"} <= cols
    assert NotificationPreference.__table__.c.organization_id.nullable is False
    assert NotificationPreference.__table__.c.user_id.nullable is False
    pk_cols = list(NotificationPreference.__table__.primary_key.columns)
    assert len(pk_cols) == 1 and pk_cols[0].name == "id"
