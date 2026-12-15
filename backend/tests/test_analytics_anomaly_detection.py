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


from app.analytics.anomaly_detection import detect_night_consumption, night_hours_from_operating_hours


def _night_series(start: date, n_days: int, night_value_fn):
    readings = []
    for i in range(n_days):
        day = start + timedelta(days=i)
        readings.append(_pt(f"day{i}-noon", day, 12, "50"))  # daytime noise, never "night"
        readings.append(_pt(f"day{i}-night", day, 2, str(night_value_fn(i))))
    return readings


def test_night_hours_from_operating_hours_defaults_to_0_4_when_absent():
    assert night_hours_from_operating_hours(None) == frozenset({0, 1, 2, 3, 4})


def test_night_hours_from_operating_hours_uses_opens_closes_when_present():
    hours = night_hours_from_operating_hours({"opens_at": 8, "closes_at": 20})
    assert hours == frozenset(set(range(24)) - set(range(8, 20)))


def test_detect_night_consumption_flags_abnormal_night_usage():
    readings = _night_series(date(2026, 1, 1), 10, lambda i: 80 if i == 9 else 20)
    candidates = detect_night_consumption("site-1", "meter-1", readings)
    assert len(candidates) == 1
    assert candidates[0].anomaly_type == "night_consumption"
    assert candidates[0].period_start == date(2026, 1, 10)


def test_detect_night_consumption_ignores_daytime_readings_entirely():
    # Daytime spikes to 500 every day — never counted as "night consumption".
    readings = [_pt(f"d{i}", date(2026, 1, 1) + timedelta(days=i), 12, "500") for i in range(10)]
    assert detect_night_consumption("site-1", "meter-1", readings) == []


from app.analytics.anomaly_detection import detect_drift


def test_detect_drift_flags_a_sustained_level_shift_across_a_whole_window():
    # 7 days at ~100, then 7 days at ~140 (40% sustained increase) — a level shift, not one spike.
    readings = _series(date(2026, 1, 1), 14, lambda i, d: 140 if i >= 7 else 100)
    candidates = detect_drift("site-1", "meter-1", readings)
    assert len(candidates) == 1
    c = candidates[0]
    assert c.anomaly_type == "drift"
    assert c.period_start == date(2026, 1, 8)
    assert c.period_end == date(2026, 1, 14)
    assert c.deviation_pct == Decimal("40.00")


def test_detect_drift_does_not_flag_a_single_anomalous_day_inside_a_stable_window():
    readings = _series(date(2026, 1, 1), 14, lambda i, d: 400 if i == 13 else 100)
    # A single-day spike moves the recent 7-day mean only modestly; well under the 20% threshold.
    assert detect_drift("site-1", "meter-1", readings) == []


def test_detect_drift_requires_two_full_windows_of_history():
    readings = _series(date(2026, 1, 1), 10, lambda i, d: 140 if i >= 7 else 100)
    assert detect_drift("site-1", "meter-1", readings) == []


from app.analytics.anomaly_detection import SiteConsumptionSummary, detect_cross_site_deviation


def _site(site_id, site_type, area_m2, total_kwh):
    return SiteConsumptionSummary(site_id=site_id, site_type=site_type,
                                   area_m2=Decimal(area_m2), total_consumption_kwh=Decimal(total_kwh),
                                   data_source_ids=[f"{site_id}-bill"])


def test_detect_cross_site_deviation_flags_a_site_far_above_its_peer_median():
    sites = [_site("s1", "store", "100", "500"), _site("s2", "store", "100", "100"),
             _site("s3", "store", "100", "110")]
    candidates = detect_cross_site_deviation(sites, date(2026, 1, 1), date(2026, 1, 31))
    assert len(candidates) == 1
    assert candidates[0].anomaly_type == "cross_site_deviation"
    assert candidates[0].site_id == "s1"
    assert candidates[0].deviation_kwh is None  # intensity metric, not a kWh amount — see ADR-0010


def test_detect_cross_site_deviation_never_compares_across_incompatible_site_types():
    sites = [_site("s1", "store", "100", "500"), _site("s2", "hospital", "100", "100"),
              _site("s3", "hospital", "100", "110")]
    # "s1" has no same-type peers at all (its only group member) — never compared to the hospitals.
    assert detect_cross_site_deviation(sites, date(2026, 1, 1), date(2026, 1, 31)) == []


def test_detect_cross_site_deviation_requires_at_least_two_peers():
    sites = [_site("s1", "store", "100", "500"), _site("s2", "store", "100", "100")]
    assert detect_cross_site_deviation(sites, date(2026, 1, 1), date(2026, 1, 31)) == []
