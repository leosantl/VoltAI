def test_anomaly_model_has_a_single_id_primary_key_and_is_not_excluded_from_audit():
    # Imported lazily: this module doesn't exist until Task 3 lands.
    from app.models.anomaly import Anomaly
    from app.audit.interceptor import AUDITED_EXCLUDE

    pk_cols = list(Anomaly.__table__.primary_key.columns)
    assert len(pk_cols) == 1 and pk_cols[0].name == "id", (
        "Anomaly has a non-single-id primary key and must be added to AUDITED_EXCLUDE "
        "(see RolePermission's entry for why)"
    )
    assert Anomaly not in AUDITED_EXCLUDE
