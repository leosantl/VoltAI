def test_notifications_table_has_expected_columns_and_constraints():
    from app.models.notification import Notification
    cols = {c.name for c in Notification.__table__.columns}
    assert {"id", "organization_id", "user_id", "type", "severity", "title", "body",
            "related_entity_type", "related_entity_id", "channel", "status", "acknowledged_at",
            "escalated_to_user_id", "created_at", "updated_at"} <= cols
    assert Notification.__table__.c.organization_id.nullable is False
    assert Notification.__table__.c.user_id.nullable is False
    assert Notification.__table__.c.related_entity_type.nullable is True
    assert Notification.__table__.c.related_entity_id.nullable is True
    assert Notification.__table__.c.acknowledged_at.nullable is True
    assert Notification.__table__.c.escalated_to_user_id.nullable is True
    constraint_names = {c.name for c in Notification.__table__.constraints}
    assert "ck_notifications_type" in constraint_names
    assert "ck_notifications_severity" in constraint_names
    assert "ck_notifications_channel" in constraint_names
    assert "ck_notifications_status" in constraint_names
