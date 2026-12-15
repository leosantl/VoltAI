def test_savings_measurements_table_has_expected_columns_and_constraints():
    from app.models.savings_measurement import SavingsMeasurement
    cols = {c.name for c in SavingsMeasurement.__table__.columns}
    assert {"id", "organization_id", "action_plan_id", "baseline_id", "method", "period_start",
            "period_end", "baseline_consumption", "adjusted_baseline_consumption",
            "actual_consumption", "estimated_savings", "verified_savings", "savings_type",
            "adjustment_factors", "evidence_file_ids", "created_at", "updated_at"} <= cols
    assert SavingsMeasurement.__table__.c.organization_id.nullable is False
    assert SavingsMeasurement.__table__.c.baseline_id.nullable is False
    assert SavingsMeasurement.__table__.c.actual_consumption.nullable is False
    assert SavingsMeasurement.__table__.c.adjusted_baseline_consumption.nullable is True
    assert SavingsMeasurement.__table__.c.verified_savings.nullable is True
    constraint_names = {c.name for c in SavingsMeasurement.__table__.constraints}
    assert "ck_savings_measurements_method" in constraint_names
    assert "ck_savings_measurements_savings_type" in constraint_names
    assert "ck_savings_measurements_period_range" in constraint_names
    assert "ck_savings_measurements_baseline_consumption_nonnegative" in constraint_names
    assert "ck_savings_measurements_actual_consumption_nonnegative" in constraint_names
