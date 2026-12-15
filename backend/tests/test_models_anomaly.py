def test_anomalies_table_has_expected_columns_and_constraints():
    from app.models.anomaly import Anomaly
    cols = {c.name for c in Anomaly.__table__.columns}
    assert {"id", "organization_id", "site_id", "meter_id", "detected_at", "period_start",
            "period_end", "anomaly_type", "severity", "estimated_impact_amount", "confidence",
            "methodology_version", "assumptions", "data_source_ids", "status",
            "explanation_text", "created_at", "updated_at"} <= cols
    assert Anomaly.__table__.c.organization_id.nullable is False
    assert Anomaly.__table__.c.site_id.nullable is False
    assert Anomaly.__table__.c.meter_id.nullable is True
    assert Anomaly.__table__.c.estimated_impact_amount.nullable is True
    constraint_names = {c.name for c in Anomaly.__table__.constraints}
    assert "ck_anomalies_anomaly_type" in constraint_names
    assert "ck_anomalies_severity" in constraint_names
    assert "ck_anomalies_status" in constraint_names
    assert "ck_anomalies_period_range" in constraint_names
    assert "ck_anomalies_confidence_range" in constraint_names
