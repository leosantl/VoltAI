from datetime import datetime, timedelta, timezone
from app.analytics.retention_policy import resolve_retention_cutoffs


def test_resolves_a_configured_day_count_to_a_cutoff_datetime():
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    cutoffs = resolve_retention_cutoffs({"meter_readings_days": 30}, now)
    assert cutoffs["meter_readings_days"] == now - timedelta(days=30)


def test_missing_key_means_keep_forever():
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    cutoffs = resolve_retention_cutoffs({}, now)
    assert cutoffs["meter_readings_days"] is None
    assert cutoffs["notifications_days"] is None


def test_zero_or_negative_days_also_means_keep_forever_not_delete_everything():
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    assert resolve_retention_cutoffs({"notifications_days": 0}, now)["notifications_days"] is None
    assert resolve_retention_cutoffs({"notifications_days": -5}, now)["notifications_days"] is None


def test_a_non_integer_value_is_ignored_defensively_rather_than_crashing():
    now = datetime(2027, 1, 1, tzinfo=timezone.utc)
    cutoffs = resolve_retention_cutoffs({"meter_readings_days": "thirty"}, now)
    assert cutoffs["meter_readings_days"] is None
