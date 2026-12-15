# backend/app/analytics/anomaly_pipeline.py
from app.analytics.anomaly_detection import AnomalyCandidate
from app.analytics.anomaly_impact import estimate_financial_impact
from app.analytics.anomaly_severity import classify_severity
from app.analytics.anomaly_explanation import explain_anomaly


def finalize_anomaly_candidate(candidate: AnomalyCandidate, rates: dict | None) -> dict:
    """Capstone of the M3-1/M3-2/M3-4 pipeline: turns one pure `AnomalyCandidate` into a plain
    dict ready to be passed as `Anomaly(**record, organization_id=...)` (the DB-touching caller
    in `app/jobs/anomaly_detection.py` adds `organization_id` and converts id strings to
    `uuid.UUID`). Pure/DB-free: `rates` must already be the caller's own tariff lookup, never
    looked up here."""
    severity = classify_severity(candidate.deviation_pct)
    estimated_impact_amount = (
        estimate_financial_impact(candidate.deviation_kwh, rates)
        if candidate.deviation_kwh is not None else None
    )
    explanation_text = explain_anomaly(
        candidate.anomaly_type, severity, candidate.period_start, candidate.period_end,
        candidate.deviation_pct, estimated_impact_amount,
    )
    assumptions = {
        "notes": candidate.notes,
        "expected_value": str(candidate.expected_value),
        "actual_value": str(candidate.actual_value),
        "deviation_pct": str(candidate.deviation_pct),
        "chart_points": candidate.chart_points,
    }
    return {
        "site_id": candidate.site_id, "meter_id": candidate.meter_id,
        "anomaly_type": candidate.anomaly_type,
        "period_start": candidate.period_start, "period_end": candidate.period_end,
        "severity": severity, "estimated_impact_amount": estimated_impact_amount,
        "confidence": candidate.confidence, "methodology_version": candidate.methodology_version,
        "assumptions": assumptions, "data_source_ids": candidate.data_source_ids,
        "status": "open", "explanation_text": explanation_text,
    }
