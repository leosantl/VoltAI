from datetime import datetime, timedelta, timezone
from app.analytics.heartbeat import HEARTBEAT_STALE_AFTER_SECONDS, is_integration_stale


def test_is_integration_stale_true_when_never_heartbeated():
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    assert is_integration_stale(None, now) is True


def test_is_integration_stale_false_for_a_recent_heartbeat():
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    last = now - timedelta(seconds=HEARTBEAT_STALE_AFTER_SECONDS - 1)
    assert is_integration_stale(last, now) is False


def test_is_integration_stale_true_exactly_at_the_threshold():
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    last = now - timedelta(seconds=HEARTBEAT_STALE_AFTER_SECONDS)
    assert is_integration_stale(last, now) is True


def test_is_integration_stale_true_well_past_the_threshold():
    now = datetime(2026, 12, 15, tzinfo=timezone.utc)
    last = now - timedelta(seconds=HEARTBEAT_STALE_AFTER_SECONDS * 10)
    assert is_integration_stale(last, now) is True
