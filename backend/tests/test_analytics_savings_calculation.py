from datetime import datetime, timedelta, timezone
from decimal import Decimal
from app.analytics.savings_calculation import (
    compute_savings, is_eligible_for_verification, VERIFICATION_ELIGIBILITY_DAYS,
)


def test_compute_savings_is_positive_for_a_consumption_reduction():
    # reference (adjusted or plain baseline) 3000, actual 2400 -> 600 kWh saved.
    assert compute_savings(Decimal("3000.000"), Decimal("2400.000")) == Decimal("600.000")


def test_compute_savings_is_negative_for_a_consumption_increase():
    # Never clamped to zero -- a real increase is reported as a real negative number.
    assert compute_savings(Decimal("1000.000"), Decimal("1200.000")) == Decimal("-200.000")


def test_compute_savings_is_zero_when_unchanged():
    assert compute_savings(Decimal("1000.000"), Decimal("1000.000")) == Decimal("0.000")


def test_is_eligible_for_verification_true_once_the_threshold_has_passed():
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    completed_at = now - timedelta(days=VERIFICATION_ELIGIBILITY_DAYS + 1)
    assert is_eligible_for_verification(completed_at, now) is True


def test_is_eligible_for_verification_true_exactly_at_the_threshold():
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    completed_at = now - timedelta(days=VERIFICATION_ELIGIBILITY_DAYS)
    assert is_eligible_for_verification(completed_at, now) is True


def test_is_eligible_for_verification_false_before_the_threshold():
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    completed_at = now - timedelta(days=VERIFICATION_ELIGIBILITY_DAYS - 1)
    assert is_eligible_for_verification(completed_at, now) is False
