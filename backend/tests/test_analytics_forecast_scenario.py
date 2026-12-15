# backend/tests/test_analytics_forecast_scenario.py
from decimal import Decimal
from app.analytics.forecast_engine import MonthlyObservation
from app.analytics.forecast_scenario import apply_night_consumption_reduction


def test_apply_night_consumption_reduction_scales_down_months_with_a_known_night_share():
    history = [MonthlyObservation(period="2025-01", value=Decimal("1000.000"))]
    night_share = {"2025-01": Decimal("0.30")}
    adjusted = apply_night_consumption_reduction(history, night_share, Decimal("15"))
    assert adjusted[0].value == Decimal("955.000")  # 1000 * (1 - 0.30*0.15)


def test_apply_night_consumption_reduction_leaves_months_without_a_night_share_unchanged():
    history = [MonthlyObservation(period="2025-02", value=Decimal("500.000"))]
    adjusted = apply_night_consumption_reduction(history, {}, Decimal("15"))
    assert adjusted[0].value == Decimal("500.000")


def test_apply_night_consumption_reduction_is_a_no_op_at_zero_percent():
    history = [MonthlyObservation(period="2025-03", value=Decimal("200.000"))]
    adjusted = apply_night_consumption_reduction(
        history, {"2025-03": Decimal("0.50")}, Decimal("0"))
    assert adjusted[0].value == Decimal("200.000")


def test_apply_night_consumption_reduction_preserves_month_order_and_count():
    history = [
        MonthlyObservation(period="2025-01", value=Decimal("100.000")),
        MonthlyObservation(period="2025-02", value=Decimal("200.000")),
    ]
    adjusted = apply_night_consumption_reduction(history, {}, Decimal("10"))
    assert [o.period for o in adjusted] == ["2025-01", "2025-02"]
