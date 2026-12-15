from decimal import Decimal
from app.analytics.anomaly_impact import rate_per_kwh_from_tariff, estimate_financial_impact


def test_rate_per_kwh_from_tariff_sums_te_and_tusd():
    assert rate_per_kwh_from_tariff({"te": 0.75, "tusd": 0.35}) == Decimal("1.10")


def test_rate_per_kwh_from_tariff_is_none_when_rates_missing_or_incomplete():
    assert rate_per_kwh_from_tariff(None) is None
    assert rate_per_kwh_from_tariff({}) is None
    assert rate_per_kwh_from_tariff({"te": 0.75}) is None


def test_estimate_financial_impact_uses_the_given_rate_never_a_fixed_value():
    impact = estimate_financial_impact(Decimal("150.000"), {"te": 0.75, "tusd": 0.35})
    assert impact == Decimal("165.00")  # 150 * 1.10


def test_estimate_financial_impact_is_none_without_a_registered_tariff():
    assert estimate_financial_impact(Decimal("150.000"), None) is None


def test_estimate_financial_impact_uses_absolute_deviation():
    impact = estimate_financial_impact(Decimal("-150.000"), {"te": 0.75, "tusd": 0.35})
    assert impact == Decimal("165.00")
