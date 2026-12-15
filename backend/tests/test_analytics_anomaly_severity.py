from decimal import Decimal
from app.analytics.anomaly_severity import classify_severity


def test_classify_severity_thresholds():
    assert classify_severity(Decimal("5")) == "low"
    assert classify_severity(Decimal("10")) == "medium"
    assert classify_severity(Decimal("24.99")) == "medium"
    assert classify_severity(Decimal("25")) == "high"
    assert classify_severity(Decimal("49.99")) == "high"
    assert classify_severity(Decimal("50")) == "critical"
    assert classify_severity(Decimal("200")) == "critical"


def test_classify_severity_uses_the_absolute_value():
    assert classify_severity(Decimal("-60")) == "critical"
