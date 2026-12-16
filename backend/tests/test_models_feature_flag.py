MODULE_KEYS = {
    "m1_energy_monitor", "m2_bill_intelligence", "m3_anomaly_detection", "m4_forecast_engine",
    "m5_efficiency_manager", "m6_measurement_verification", "m7_executive_intelligence",
    "m8_iot_integration_hub", "m9_notification_center", "m10_administration_security",
}


def test_feature_flag_table_has_expected_columns_and_constraints():
    from app.models.feature_flag import FeatureFlag
    cols = {c.name for c in FeatureFlag.__table__.columns}
    assert {"id", "organization_id", "module_key", "enabled", "created_at", "updated_at"} <= cols
    assert FeatureFlag.__table__.c.organization_id.nullable is False
    assert FeatureFlag.__table__.c.module_key.nullable is False
    assert FeatureFlag.__table__.c.enabled.nullable is False
    constraint_names = {c.name for c in FeatureFlag.__table__.constraints}
    assert "ck_feature_flags_module_key" in constraint_names
    ck = next(c for c in FeatureFlag.__table__.constraints
              if c.name == "ck_feature_flags_module_key")
    for key in MODULE_KEYS:
        assert key in str(ck.sqltext)
