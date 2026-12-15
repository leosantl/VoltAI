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


_NIGHT_THRESHOLD_PCT = Decimal("30")
NIGHT_CONSUMPTION_METHODOLOGY_VERSION = "night_consumption.v1"
_DEFAULT_NIGHT_HOURS = frozenset({0, 1, 2, 3, 4})


def night_hours_from_operating_hours(operating_hours: dict | None) -> frozenset:
    """"Noite" = fora do horario de operacao do site, quando `sites.operating_hours` informa
    `opens_at`/`closes_at` (horas inteiras, 0-23); cai explicitamente para 00h-04h quando o site
    nao tem horario de operacao cadastrado ainda — o mesmo tipo de fallback explicito (nunca um
    valor adivinhado silenciosamente) que `kpi.py::occupant_count_from_profile` ja usa para
    `occupancy_profile` ausente."""
    if not operating_hours:
        return _DEFAULT_NIGHT_HOURS
    opens_at = operating_hours.get("opens_at")
    closes_at = operating_hours.get("closes_at")
    if not isinstance(opens_at, int) or not isinstance(closes_at, int):
        return _DEFAULT_NIGHT_HOURS
    return frozenset(h for h in range(24) if not (opens_at <= h < closes_at))


def detect_night_consumption(
    site_id: str, meter_id: str, readings: list[ReadingPoint],
    operating_hours: dict | None = None,
) -> list[AnomalyCandidate]:
    """M3-1 'consumo noturno fora de padrao': the exact same trailing-baseline rule as
    `detect_spikes`, restricted to readings whose hour falls inside the site's night window."""
    night_hours = night_hours_from_operating_hours(operating_hours)
    night_readings = [r for r in readings if r.ts.hour in night_hours]
    daily = _daily_totals(night_readings)
    ids_by_day = _ids_by_day(night_readings)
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
        if deviation_pct < _NIGHT_THRESHOLD_PCT:
            continue
        expected = baseline_mean.quantize(Decimal("0.001"))
        data_source_ids = [rid for d in window for rid in ids_by_day[d]] + ids_by_day[day]
        candidates.append(AnomalyCandidate(
            anomaly_type="night_consumption", site_id=site_id, meter_id=meter_id,
            period_start=day, period_end=day,
            expected_value=expected, actual_value=actual, deviation_pct=deviation_pct,
            deviation_kwh=(actual - baseline_mean).quantize(Decimal("0.001")),
            confidence=_scaled_confidence(deviation_pct, _NIGHT_THRESHOLD_PCT),
            notes=[f"consumo noturno = leituras com hora (UTC) em {sorted(night_hours)}; "
                   f"baseline = media dos {_BASELINE_WINDOW_DAYS} dias anteriores"],
            data_source_ids=data_source_ids,
            chart_points=[
                {"period": f"baseline ({window[0].isoformat()} a {window[-1].isoformat()})",
                 "expected": str(expected), "actual": str(expected)},
                {"period": day.isoformat(), "expected": str(expected), "actual": str(actual)},
            ],
            methodology_version=NIGHT_CONSUMPTION_METHODOLOGY_VERSION,
        ))
    return candidates


_DRIFT_WINDOW_DAYS = 7
_DRIFT_THRESHOLD_PCT = Decimal("20")
DRIFT_METHODOLOGY_VERSION = "drift.v1"


def _median(values: list[Decimal]) -> Decimal:
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2 == 1:
        return ordered[mid]
    return (ordered[mid - 1] + ordered[mid]) / 2


def detect_drift(site_id: str, meter_id: str, readings: list[ReadingPoint]) -> list[AnomalyCandidate]:
    """M3-1 'mudanca brusca': compares the mean of the most recent `_DRIFT_WINDOW_DAYS` days
    against the mean of the `_DRIFT_WINDOW_DAYS` days immediately before that — a *sustained*
    level shift across a whole window, not a single anomalous day (that is `detect_spikes`'s
    job). Requires at least 2x `_DRIFT_WINDOW_DAYS` of history; otherwise no opinion. Flags both
    directions (a sustained drop can itself signal a metering fault), unlike `detect_spikes`/
    `detect_night_consumption`, which only flag increases."""
    daily = _daily_totals(readings)
    ids_by_day = _ids_by_day(readings)
    days = sorted(daily)
    if len(days) < 2 * _DRIFT_WINDOW_DAYS:
        return []
    recent_days = days[-_DRIFT_WINDOW_DAYS:]
    baseline_days = days[-2 * _DRIFT_WINDOW_DAYS:-_DRIFT_WINDOW_DAYS]
    # Median, not mean, of each window: a single anomalous day inside an otherwise-stable
    # window must never look like a sustained level shift (that is detect_spikes's job). A
    # 7-sample mean is not robust to one outlier (one 4x day already moves a 7-day mean by
    # >40%), so drift — unlike detect_spikes/detect_night_consumption's threshold check against
    # a single day's own total — compares medians, which only move when *most* of the window
    # has shifted.
    baseline_mean = _median([daily[d] for d in baseline_days])
    if baseline_mean == 0:
        return []
    recent_mean = _median([daily[d] for d in recent_days])
    deviation_pct = _percent_deviation(baseline_mean, recent_mean)
    if abs(deviation_pct) < _DRIFT_THRESHOLD_PCT:
        return []
    expected = baseline_mean.quantize(Decimal("0.001"))
    actual = recent_mean.quantize(Decimal("0.001"))
    data_source_ids = [rid for d in baseline_days + recent_days for rid in ids_by_day[d]]
    return [AnomalyCandidate(
        anomaly_type="drift", site_id=site_id, meter_id=meter_id,
        period_start=recent_days[0], period_end=recent_days[-1],
        expected_value=expected, actual_value=actual, deviation_pct=deviation_pct,
        deviation_kwh=(recent_mean - baseline_mean).quantize(Decimal("0.001")),
        confidence=_scaled_confidence(deviation_pct, _DRIFT_THRESHOLD_PCT),
        notes=[f"baseline = media diaria dos {_DRIFT_WINDOW_DAYS} dias anteriores "
               f"({baseline_days[0].isoformat()} a {baseline_days[-1].isoformat()}); "
               f"periodo recente de mesmo tamanho de janela "
               f"({recent_days[0].isoformat()} a {recent_days[-1].isoformat()})"],
        data_source_ids=data_source_ids,
        chart_points=[
            {"period": f"baseline ({baseline_days[0].isoformat()} a {baseline_days[-1].isoformat()})",
             "expected": str(expected), "actual": str(expected)},
            {"period": f"recente ({recent_days[0].isoformat()} a {recent_days[-1].isoformat()})",
             "expected": str(expected), "actual": str(actual)},
        ],
        methodology_version=DRIFT_METHODOLOGY_VERSION,
    )]


_CROSS_SITE_THRESHOLD_PCT = Decimal("40")
CROSS_SITE_DEVIATION_METHODOLOGY_VERSION = "cross_site_deviation.v1"


@dataclass
class SiteConsumptionSummary:
    site_id: str
    site_type: str
    area_m2: Decimal
    total_consumption_kwh: Decimal
    data_source_ids: list[str]


# Note: `_median` is already defined above (Task 9's `detect_drift` needed it ahead of this
# task — see Task 9's deviation note); it is not redefined here.


def detect_cross_site_deviation(
    sites: list[SiteConsumptionSummary], period_start: date, period_end: date,
) -> list[AnomalyCandidate]:
    """M3-1 'desvio entre unidades comparaveis': compares each site's kWh/m2 against the median
    kWh/m2 of its whole same-`type` peer group (itself included) — matching M7-3's own rule
    ("nunca uma loja com um hospital sem normalizacao explicita"). The median is computed over
    the *whole* group, not "every other member excluding the subject": with a small group (e.g.
    3 sites), excluding the subject can leave as few as 2 remaining peers, and averaging just 2
    values is exactly as outlier-sensitive as a mean — defeating the reason median was chosen
    over mean in the first place. A median that includes the subject stays robust to a single
    outlier once the group has >=3 members (the outlier itself never becomes the median), which
    is exactly the property this detector depends on. Requires at least 3 members of the same
    type (comparing to only 1 or 2 total members leaves no meaningful baseline); `deviation_kwh`
    is always `None` for this type: kWh/m2 is an intensity metric, not a kWh amount, so no dollar
    impact is estimated for it in this phase (see ADR-0010)."""
    by_type: dict[str, list[SiteConsumptionSummary]] = {}
    for s in sites:
        if s.area_m2 > 0:
            by_type.setdefault(s.site_type, []).append(s)

    candidates: list[AnomalyCandidate] = []
    for site_type, group in by_type.items():
        if len(group) < 3:
            continue
        group_intensities = [g.total_consumption_kwh / g.area_m2 for g in group]
        peer_median = _median(group_intensities)
        if peer_median == 0:
            continue
        for subject in group:
            subject_intensity = subject.total_consumption_kwh / subject.area_m2
            deviation_pct = _percent_deviation(peer_median, subject_intensity)
            if abs(deviation_pct) < _CROSS_SITE_THRESHOLD_PCT:
                continue
            peers = [s for s in group if s.site_id != subject.site_id]
            expected = peer_median.quantize(Decimal("0.0001"))
            actual = subject_intensity.quantize(Decimal("0.0001"))
            data_source_ids = subject.data_source_ids + [i for p in peers for i in p.data_source_ids]
            candidates.append(AnomalyCandidate(
                anomaly_type="cross_site_deviation", site_id=subject.site_id, meter_id=None,
                period_start=period_start, period_end=period_end,
                expected_value=expected, actual_value=actual, deviation_pct=deviation_pct,
                deviation_kwh=None,
                confidence=_scaled_confidence(deviation_pct, _CROSS_SITE_THRESHOLD_PCT),
                notes=[f"mediana de {len(peers)} unidades do tipo {site_type!r} = {expected} "
                       f"kWh/m2 no periodo {period_start.isoformat()} a {period_end.isoformat()}"],
                data_source_ids=data_source_ids,
                chart_points=[
                    {"period": f"mediana de pares ({site_type})", "expected": str(expected),
                     "actual": str(expected)},
                    {"period": f"unidade {subject.site_id}", "expected": str(expected),
                     "actual": str(actual)},
                ],
                methodology_version=CROSS_SITE_DEVIATION_METHODOLOGY_VERSION,
            ))
    return candidates
