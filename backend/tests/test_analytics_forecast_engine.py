# backend/tests/test_analytics_forecast_engine.py
from decimal import Decimal
from app.analytics.forecast_engine import MonthlyObservation, ForecastPoint, _ols_trend


def test_ols_trend_recovers_slope_and_intercept_of_a_perfectly_linear_series():
    values = [Decimal(v) for v in ("100", "110", "120", "130", "140", "150")]
    slope, intercept = _ols_trend(values)
    assert slope == Decimal("10")
    assert intercept == Decimal("100")


def test_ols_trend_is_zero_slope_for_a_perfectly_flat_series():
    values = [Decimal("50")] * 6
    slope, intercept = _ols_trend(values)
    assert slope == Decimal("0")
    assert intercept == Decimal("50")
