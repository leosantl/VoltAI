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
