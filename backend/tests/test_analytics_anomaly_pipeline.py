# backend/tests/test_analytics_anomaly_pipeline.py
from datetime import date
from decimal import Decimal
from app.analytics.anomaly_detection import AnomalyCandidate
from app.analytics.anomaly_pipeline import finalize_anomaly_candidate


def _candidate(deviation_pct, deviation_kwh):
    return AnomalyCandidate(
        anomaly_type="spike", site_id="site-1", meter_id="meter-1",
        period_start=date(2026, 1, 10), period_end=date(2026, 1, 10),
        expected_value=Decimal("100.000"), actual_value=Decimal("250.000"),
        deviation_pct=Decimal(deviation_pct), deviation_kwh=Decimal(deviation_kwh) if deviation_kwh else None,
        confidence=Decimal("0.75"), notes=["baseline note"],
        data_source_ids=["r1", "r2"],
        chart_points=[{"period": "baseline", "expected": "100.000", "actual": "100.000"}],
        methodology_version="spike.v1",
    )


def test_finalize_anomaly_candidate_attaches_severity_impact_and_explanation():
    candidate = _candidate("150.00", "150.000")
    record = finalize_anomaly_candidate(candidate, {"te": 0.75, "tusd": 0.35})

    assert record["site_id"] == "site-1"
    assert record["meter_id"] == "meter-1"
    assert record["anomaly_type"] == "spike"
    assert record["severity"] == "critical"
    assert record["estimated_impact_amount"] == Decimal("165.00")
    assert record["confidence"] == Decimal("0.75")
    assert record["methodology_version"] == "spike.v1"
    assert record["status"] == "open"
    assert "R$ 165.00" in record["explanation_text"]
    assert record["assumptions"]["notes"] == ["baseline note"]
    assert record["assumptions"]["expected_value"] == "100.000"
    assert record["assumptions"]["deviation_pct"] == "150.00"
    assert record["assumptions"]["chart_points"][0]["period"] == "baseline"
    assert record["data_source_ids"] == ["r1", "r2"]


def test_finalize_anomaly_candidate_has_no_impact_without_rates():
    record = finalize_anomaly_candidate(_candidate("150.00", "150.000"), None)
    assert record["estimated_impact_amount"] is None
    assert "não pôde ser estimado" in record["explanation_text"]


def test_finalize_anomaly_candidate_has_no_impact_when_deviation_kwh_is_none():
    # cross_site_deviation's own case: an intensity metric, not a kWh amount.
    record = finalize_anomaly_candidate(_candidate("150.00", None), {"te": 0.75, "tusd": 0.35})
    assert record["estimated_impact_amount"] is None
