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


# backend/tests/test_analytics_forecast_engine.py (append)
from app.analytics.forecast_engine import forecast_monthly_series


def test_forecast_monthly_series_extrapolates_a_perfect_linear_trend_with_zero_width_interval():
    periods = [f"2025-{m:02d}" for m in range(1, 7)]
    values = [Decimal(v) for v in ("100", "110", "120", "130", "140", "150")]
    history = [MonthlyObservation(period=p, value=v) for p, v in zip(periods, values)]

    points = forecast_monthly_series(history, 1)

    assert len(points) == 1
    point = points[0]
    assert point.period_start.isoformat() == "2025-07-01"
    assert point.predicted_value == Decimal("160.000")
    # Zero residual noise in a perfectly linear series -> a zero-width band, not an omitted one.
    assert point.confidence_low == Decimal("160.000")
    assert point.confidence_high == Decimal("160.000")


def test_forecast_monthly_series_returns_empty_list_below_minimum_history():
    periods = [f"2025-{m:02d}" for m in range(1, 6)]  # only 5 months
    history = [MonthlyObservation(period=p, value=Decimal("100")) for p in periods]
    assert forecast_monthly_series(history, 3) == []


def test_forecast_monthly_series_confidence_band_is_present_and_properly_ordered_for_noisy_history():
    periods = [f"2025-{m:02d}" for m in range(1, 7)]
    values = [Decimal(v) for v in ("100", "108", "99", "115", "104", "112")]
    history = [MonthlyObservation(period=p, value=v) for p, v in zip(periods, values)]

    points = forecast_monthly_series(history, 1)

    assert len(points) == 1
    point = points[0]
    assert point.confidence_low is not None and point.confidence_high is not None
    assert point.confidence_low < point.predicted_value < point.confidence_high


def test_forecast_monthly_series_projects_a_higher_value_for_a_historically_seasonal_month():
    periods, values = [], []
    for year in (2024, 2025):
        for month in range(1, 13):
            periods.append(f"{year}-{month:02d}")
            values.append(Decimal("120") if month == 12 else Decimal("100"))
    history = [MonthlyObservation(period=p, value=v) for p, v in zip(periods, values)]

    points = forecast_monthly_series(history, 12)  # 2026-01 .. 2026-12

    by_month = {p.period_start.month: p for p in points}
    assert by_month[12].predicted_value > by_month[1].predicted_value + Decimal("10")


# backend/tests/test_analytics_forecast_engine.py (append)
import pytest
from datetime import date
from app.analytics.forecast_engine import aggregate_annual_forecast


def test_aggregate_annual_forecast_sums_values_and_propagates_confidence_as_root_sum_of_squares():
    monthly_points = [
        ForecastPoint(period_start=date(2026, m, 1), period_end=date(2026, m, 28),
                      predicted_value=Decimal("100"), confidence_low=Decimal("95"),
                      confidence_high=Decimal("105"))
        for m in range(1, 5)
    ]
    annual = aggregate_annual_forecast(monthly_points)
    assert annual.predicted_value == Decimal("400.000")
    assert annual.confidence_high == Decimal("410.000")
    assert annual.confidence_low == Decimal("390.000")
    assert annual.period_start == date(2026, 1, 1)
    assert annual.period_end == date(2026, 4, 28)


def test_aggregate_annual_forecast_rejects_an_empty_list():
    with pytest.raises(ValueError):
        aggregate_annual_forecast([])
