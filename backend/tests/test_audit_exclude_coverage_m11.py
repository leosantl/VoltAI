def test_notification_preference_model_has_a_single_id_primary_key_and_is_not_audit_excluded():
    from app.audit.interceptor import AUDITED_EXCLUDE
    from app.models.notification_preference import NotificationPreference

    pk_cols = list(NotificationPreference.__table__.primary_key.columns)
    assert len(pk_cols) == 1 and pk_cols[0].name == "id"
    assert NotificationPreference not in AUDITED_EXCLUDE
