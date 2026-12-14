from decimal import Decimal
import pytest


def test_kwh_per_m2_divides_total_consumption_by_area():
    from app.analytics.kpi import kwh_per_m2
    assert kwh_per_m2(Decimal("1000.000"), Decimal("200.00")) == Decimal("5.00")


def test_kwh_per_m2_rejects_non_positive_area():
    from app.analytics.kpi import kwh_per_m2
    with pytest.raises(ValueError):
        kwh_per_m2(Decimal("1000.000"), Decimal("0"))


def test_occupant_count_from_profile_reads_the_occupant_count_key():
    from app.analytics.kpi import occupant_count_from_profile
    assert occupant_count_from_profile({"occupant_count": 50}) == 50


def test_occupant_count_from_profile_returns_none_when_missing_or_invalid():
    from app.analytics.kpi import occupant_count_from_profile
    assert occupant_count_from_profile(None) is None
    assert occupant_count_from_profile({}) is None
    assert occupant_count_from_profile({"occupant_count": 0}) is None
    assert occupant_count_from_profile({"occupant_count": -5}) is None
