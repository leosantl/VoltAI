# backend/tests/test_analytics_anomaly_explanation.py
from datetime import date
from decimal import Decimal
from app.analytics.anomaly_explanation import explain_anomaly


def test_explain_anomaly_spike_with_impact():
    text = explain_anomaly("spike", "high", date(2026, 1, 10), date(2026, 1, 10),
                            Decimal("150.00"), Decimal("165.00"))
    assert "Pico de consumo" in text
    assert "2026-01-10" in text
    assert "150.00% acima" in text
    assert "severidade high" in text
    assert "R$ 165.00" in text


def test_explain_anomaly_without_impact_says_so_explicitly():
    text = explain_anomaly("night_consumption", "medium", date(2026, 1, 10), date(2026, 1, 10),
                            Decimal("40.00"), None)
    assert "nao pode ser estimado" in text or "não pôde ser estimado" in text


def test_explain_anomaly_renders_a_date_range_for_multi_day_periods():
    text = explain_anomaly("drift", "critical", date(2026, 1, 8), date(2026, 1, 14),
                            Decimal("-40.00"), None)
    assert "2026-01-08 a 2026-01-14" in text
    assert "40.00% abaixo" in text  # negative deviation renders as "abaixo"


def test_explain_anomaly_covers_every_anomaly_type():
    for anomaly_type in ("spike", "night_consumption", "drift", "cross_site_deviation"):
        text = explain_anomaly(anomaly_type, "low", date(2026, 1, 1), date(2026, 1, 1),
                                Decimal("12.00"), None)
        assert anomaly_type not in text  # the raw type code never leaks into the sentence
        assert len(text) > 0
