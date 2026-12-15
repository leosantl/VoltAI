def test_baselines_table_has_expected_columns_and_constraints():
    from app.models.baseline import Baseline
    cols = {c.name for c in Baseline.__table__.columns}
    assert {"id", "organization_id", "site_id", "action_plan_id", "method", "period_start",
            "period_end", "baseline_consumption", "unit", "computed_at", "created_at"} <= cols
    assert "updated_at" not in cols  # append-only: no updated_at column at all (Assumption 3)
    assert Baseline.__table__.c.organization_id.nullable is False
    assert Baseline.__table__.c.site_id.nullable is False
    assert Baseline.__table__.c.action_plan_id.nullable is False
    constraint_names = {c.name for c in Baseline.__table__.constraints}
    assert "ck_baselines_method" in constraint_names
    assert "ck_baselines_period_range" in constraint_names
    assert "ck_baselines_baseline_consumption_nonnegative" in constraint_names
