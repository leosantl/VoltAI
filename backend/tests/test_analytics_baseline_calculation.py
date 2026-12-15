from decimal import Decimal
import pytest
from app.analytics.baseline_calculation import (
    compute_baseline_consumption, validate_baseline_method, VALID_BASELINE_METHODS,
)


def test_compute_baseline_consumption_sums_audited_monthly_values():
    # 1000 + 1100 + 900 = 3000 -- the worked example reused throughout this plan's later tasks.
    result = compute_baseline_consumption(
        [Decimal("1000.000"), Decimal("1100.000"), Decimal("900.000")])
    assert result == Decimal("3000.000")


def test_compute_baseline_consumption_is_none_when_there_is_no_audited_history():
    # No opinion, not a guessed zero -- mirrors every prior phase's "null, not a guessed number".
    assert compute_baseline_consumption([]) is None


def test_compute_baseline_consumption_rejects_a_negative_value():
    with pytest.raises(ValueError):
        compute_baseline_consumption([Decimal("1000.000"), Decimal("-5.000")])


def test_validate_baseline_method_accepts_each_recognized_value():
    for method in VALID_BASELINE_METHODS:
        assert validate_baseline_method(method) == method


def test_validate_baseline_method_rejects_an_unknown_value():
    with pytest.raises(ValueError):
        validate_baseline_method("IPMVP_Z")
