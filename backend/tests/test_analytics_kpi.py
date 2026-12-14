from decimal import Decimal
import pytest


def test_kwh_per_m2_divides_total_consumption_by_area():
    from app.analytics.kpi import kwh_per_m2
    assert kwh_per_m2(Decimal("1000.000"), Decimal("200.00")) == Decimal("5.00")


def test_kwh_per_m2_rejects_non_positive_area():
    from app.analytics.kpi import kwh_per_m2
    with pytest.raises(ValueError):
        kwh_per_m2(Decimal("1000.000"), Decimal("0"))
