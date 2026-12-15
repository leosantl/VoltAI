# backend/tests/test_analytics_efficiency_scoring.py
from decimal import Decimal
import pytest
from app.analytics.efficiency_scoring import (
    normalize_impact, ease_weight, compute_priority_score,
)


def test_normalize_impact_scales_linearly_up_to_the_reference_amount():
    assert normalize_impact(Decimal("2500.00")) == Decimal("0.5000")
    assert normalize_impact(Decimal("0")) == Decimal("0.0000")


def test_normalize_impact_caps_at_one_above_the_reference_amount():
    assert normalize_impact(Decimal("10000.00")) == Decimal("1.0000")


def test_normalize_impact_rejects_a_negative_amount():
    with pytest.raises(ValueError):
        normalize_impact(Decimal("-1.00"))


def test_ease_weight_known_values():
    assert ease_weight("easy") == Decimal("1.0")
    assert ease_weight("medium") == Decimal("0.6")
    assert ease_weight("hard") == Decimal("0.3")


def test_ease_weight_rejects_an_unknown_value():
    with pytest.raises(ValueError):
        ease_weight("impossible")


def test_compute_priority_score_hand_verified_examples():
    # 2500/5000=0.5 impacto; 0.5 * 0.8 * 1.0 * 100 = 40.0
    assert compute_priority_score(Decimal("2500.00"), Decimal("0.8000"), "easy") == Decimal("40.000")
    # 1000/5000=0.2 impacto; 0.2 * 0.95 * 0.6 * 100 = 11.4
    assert compute_priority_score(Decimal("1000.00"), Decimal("0.9500"), "medium") == Decimal("11.400")
    # 10000/5000 capped at 1.0 impacto; 1.0 * 0.5 * 0.3 * 100 = 15.0
    assert compute_priority_score(Decimal("10000.00"), Decimal("0.5000"), "hard") == Decimal("15.000")
    # zero savings -> zero score regardless of confidence/ease
    assert compute_priority_score(Decimal("0"), Decimal("1.0000"), "easy") == Decimal("0.000")
