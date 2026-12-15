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


# backend/tests/test_analytics_forecast_engine.py (append)
from app.analytics.forecast_engine import _seasonal_offsets


def test_seasonal_offsets_isolates_a_single_months_deviation_from_a_flat_trend():
    periods = [f"2025-{m:02d}" for m in range(1, 13)]
    trend_fitted = [Decimal("100")] * 12
    values = [Decimal("120") if m == 12 else Decimal("100") for m in range(1, 13)]
    offsets = _seasonal_offsets(periods, trend_fitted, values)
    assert offsets[12] == Decimal("20")
    assert offsets[1] == Decimal("0")


def test_seasonal_offsets_averages_multiple_occurrences_of_the_same_calendar_month():
    periods = ["2024-12", "2025-12"]
    trend_fitted = [Decimal("100"), Decimal("110")]
    values = [Decimal("130"), Decimal("120")]  # residuals: 30, 10 -> average 20
    offsets = _seasonal_offsets(periods, trend_fitted, values)
    assert offsets[12] == Decimal("20")
