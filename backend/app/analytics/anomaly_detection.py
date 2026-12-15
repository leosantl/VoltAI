from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP

# Formulas and thresholds documented in docs/decisions/ADR-0009-anomaly-detection-engine.md
# (M3-1's literal acceptance criterion: "saida sempre com confidence, assumptions,
# data_source_ids; testado contra casos sinteticos conhecidos").


@dataclass
class ReadingPoint:
    id: str  # meter_readings.id, as str — this IS the data_source_ids ingredient
    ts: datetime
    value: Decimal


@dataclass
class AnomalyCandidate:
    anomaly_type: str
    site_id: str
    meter_id: str | None
    period_start: date
    period_end: date
    expected_value: Decimal
    actual_value: Decimal
    deviation_pct: Decimal
    deviation_kwh: Decimal | None  # None for intensity-metric types (cross_site_deviation)
    confidence: Decimal
    notes: list[str]
    data_source_ids: list[str]
    chart_points: list[dict]
    methodology_version: str


def _daily_totals(readings: list[ReadingPoint]) -> dict[date, Decimal]:
    totals: dict[date, Decimal] = {}
    for r in readings:
        day = r.ts.date()
        totals[day] = totals.get(day, Decimal("0")) + r.value
    return totals


def _ids_by_day(readings: list[ReadingPoint]) -> dict[date, list[str]]:
    ids: dict[date, list[str]] = {}
    for r in readings:
        ids.setdefault(r.ts.date(), []).append(r.id)
    return ids


def _percent_deviation(expected: Decimal, actual: Decimal) -> Decimal:
    """Signed percentage deviation of `actual` from `expected`. Never divides by a zero
    `expected` (returns 0, the only case where "no deviation" and "cannot compute" coincide
    harmlessly, since every caller already guards `expected == 0` before calling this)."""
    if expected == 0:
        return Decimal("0")
    return ((actual - expected) / expected * 100).quantize(Decimal("0.01"),
                                                            rounding=ROUND_HALF_UP)


def _scaled_confidence(deviation_pct: Decimal, threshold_pct: Decimal) -> Decimal:
    """Confidence scales linearly from 0.50 right at the minimum flagging threshold up to a
    capped 0.99 at 2x the threshold or beyond. A simple, monotonic, deterministic mapping —
    documented in ADR-0009 as a heuristic, not a calibrated statistical probability."""
    magnitude = abs(deviation_pct)
    raw = (magnitude / threshold_pct) * Decimal("0.5")
    return min(Decimal("0.99"), raw).quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)


_BASELINE_WINDOW_DAYS = 7
_SPIKE_THRESHOLD_PCT = Decimal("30")
SPIKE_METHODOLOGY_VERSION = "spike.v1"


def detect_spikes(site_id: str, meter_id: str, readings: list[ReadingPoint]) -> list[AnomalyCandidate]:
    """M3-1 'picos de consumo': flags a calendar day whose total consumption exceeds the trailing
    `_BASELINE_WINDOW_DAYS`-day mean by at least `_SPIKE_THRESHOLD_PCT`. Never flags — and never
    invents a baseline for — a day with fewer than `_BASELINE_WINDOW_DAYS` days of prior history;
    insufficient data means no opinion, not a guess (same discipline as
    `period_series.py::build_period_series`)."""
    daily = _daily_totals(readings)
    ids_by_day = _ids_by_day(readings)
    days = sorted(daily)
    candidates: list[AnomalyCandidate] = []
    for i, day in enumerate(days):
        window = days[max(0, i - _BASELINE_WINDOW_DAYS):i]
        if len(window) < _BASELINE_WINDOW_DAYS:
            continue
        baseline_mean = sum((daily[d] for d in window), Decimal("0")) / len(window)
        if baseline_mean == 0:
            continue
        actual = daily[day]
        deviation_pct = _percent_deviation(baseline_mean, actual)
        if deviation_pct < _SPIKE_THRESHOLD_PCT:
            continue
        expected = baseline_mean.quantize(Decimal("0.001"))
        data_source_ids = [rid for d in days[:i] for rid in ids_by_day[d]] + ids_by_day[day]
        candidates.append(AnomalyCandidate(
            anomaly_type="spike", site_id=site_id, meter_id=meter_id,
            period_start=day, period_end=day,
            expected_value=expected, actual_value=actual, deviation_pct=deviation_pct,
            deviation_kwh=(actual - baseline_mean).quantize(Decimal("0.001")),
            confidence=_scaled_confidence(deviation_pct, _SPIKE_THRESHOLD_PCT),
            notes=[f"baseline = media dos {_BASELINE_WINDOW_DAYS} dias anteriores "
                   f"({window[0].isoformat()} a {window[-1].isoformat()})"],
            data_source_ids=data_source_ids,
            chart_points=[
                {"period": f"baseline ({window[0].isoformat()} a {window[-1].isoformat()})",
                 "expected": str(expected), "actual": str(expected)},
                {"period": day.isoformat(), "expected": str(expected), "actual": str(actual)},
            ],
            methodology_version=SPIKE_METHODOLOGY_VERSION,
        ))
    return candidates
