def test_forecasts_table_has_expected_columns_and_constraints():
    from app.models.forecast import Forecast
    cols = {c.name for c in Forecast.__table__.columns}
    assert {"id", "organization_id", "site_id", "metric", "horizon", "period_start",
            "period_end", "predicted_value", "confidence_low", "confidence_high",
            "methodology_version", "scenario_id", "generated_at"} <= cols
    assert Forecast.__table__.c.organization_id.nullable is False
    assert Forecast.__table__.c.site_id.nullable is False
    assert Forecast.__table__.c.scenario_id.nullable is True
    assert Forecast.__table__.c.confidence_low.nullable is False
    assert Forecast.__table__.c.confidence_high.nullable is False
    constraint_names = {c.name for c in Forecast.__table__.constraints}
    assert "ck_forecasts_metric" in constraint_names
    assert "ck_forecasts_horizon" in constraint_names
    assert "ck_forecasts_period_range" in constraint_names
    assert "ck_forecasts_confidence_range" in constraint_names
