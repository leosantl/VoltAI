from datetime import date, datetime, timezone
from decimal import Decimal
from app.analytics.anomaly_detection import ReadingPoint, _daily_totals, _ids_by_day


def _pt(id_, day, hour, value):
    return ReadingPoint(id=id_, ts=datetime(day.year, day.month, day.day, hour,
                                             tzinfo=timezone.utc), value=Decimal(value))


def test_daily_totals_sums_same_day_readings_and_keeps_days_separate():
    readings = [
        _pt("r1", date(2026, 1, 1), 0, "10"),
        _pt("r2", date(2026, 1, 1), 12, "15"),
        _pt("r3", date(2026, 1, 2), 0, "20"),
    ]
    totals = _daily_totals(readings)
    assert totals == {date(2026, 1, 1): Decimal("25"), date(2026, 1, 2): Decimal("20")}


def test_ids_by_day_groups_reading_ids_per_calendar_day():
    readings = [
        _pt("r1", date(2026, 1, 1), 0, "10"),
        _pt("r2", date(2026, 1, 1), 12, "15"),
        _pt("r3", date(2026, 1, 2), 0, "20"),
    ]
    ids = _ids_by_day(readings)
    assert ids == {date(2026, 1, 1): ["r1", "r2"], date(2026, 1, 2): ["r3"]}


from datetime import timedelta
from app.analytics.anomaly_detection import detect_spikes


def _series(start: date, n_days: int, value_fn):
    readings = []
    for i in range(n_days):
        day = start + timedelta(days=i)
        readings.append(_pt(f"r{i}", day, 12, str(value_fn(i, day))))
    return readings


def test_detect_spikes_flags_a_day_well_above_the_trailing_baseline():
    readings = _series(date(2026, 1, 1), 10, lambda i, d: 250 if i == 9 else 100)
    candidates = detect_spikes("site-1", "meter-1", readings)
    assert len(candidates) == 1
    c = candidates[0]
    assert c.anomaly_type == "spike"
    assert c.period_start == c.period_end == date(2026, 1, 10)
    assert c.actual_value == Decimal("250")
    assert c.expected_value == Decimal("100.000")
    assert c.deviation_pct == Decimal("150.00")
    assert c.confidence > 0
    assert set(c.data_source_ids) == {f"r{i}" for i in range(10)}


def test_detect_spikes_does_not_flag_normal_variation():
    readings = _series(date(2026, 1, 1), 10, lambda i, d: 100 + (i % 2))
    assert detect_spikes("site-1", "meter-1", readings) == []


def test_detect_spikes_never_flags_without_a_full_baseline_window():
    # Only 5 days of history (< 7-day baseline window) — never guesses, even with a huge jump.
    readings = _series(date(2026, 1, 1), 5, lambda i, d: 500 if i == 4 else 100)
    assert detect_spikes("site-1", "meter-1", readings) == []
