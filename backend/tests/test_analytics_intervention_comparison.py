# backend/tests/test_analytics_intervention_comparison.py
from decimal import Decimal
from app.analytics.intervention_comparison import compare_before_after, ESTIMATED_NOT_VERIFIED_LABEL


def test_compare_before_after_computes_a_negative_change_pct_for_a_reduction():
    result = compare_before_after(Decimal("1000.000"), Decimal("800.000"))
    assert result.baseline_consumption_kwh == Decimal("1000.000")
    assert result.post_consumption_kwh == Decimal("800.000")
    assert result.change_pct == Decimal("-20.00")
    assert result.label == ESTIMATED_NOT_VERIFIED_LABEL
    assert "verificad" not in result.label  # the backlog's own gating word never appears here


def test_compare_before_after_computes_a_positive_change_pct_for_an_increase():
    result = compare_before_after(Decimal("1000.000"), Decimal("1250.000"))
    assert result.change_pct == Decimal("25.00")


def test_compare_before_after_is_none_when_baseline_is_zero():
    result = compare_before_after(Decimal("0"), Decimal("500.000"))
    assert result.change_pct is None
