def test_integration_model_has_a_single_id_primary_key_and_is_not_audit_excluded():
    from app.audit.interceptor import AUDITED_EXCLUDE
    from app.models.integration import Integration

    pk_cols = list(Integration.__table__.primary_key.columns)
    assert len(pk_cols) == 1 and pk_cols[0].name == "id", (
        "Integration has a non-single-id primary key and must be added to AUDITED_EXCLUDE"
    )
    assert Integration not in AUDITED_EXCLUDE
