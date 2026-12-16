from datetime import datetime, timedelta, timezone
from app.analytics.notification_escalation import ESCALATION_AFTER_HOURS, is_escalation_due


def test_a_fresh_critical_notification_is_not_due_for_escalation():
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    created_at = now - timedelta(hours=1)
    assert is_escalation_due(created_at, now) is False


def test_a_notification_older_than_the_threshold_is_due():
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    created_at = now - timedelta(hours=ESCALATION_AFTER_HOURS, seconds=1)
    assert is_escalation_due(created_at, now) is True


def test_exactly_at_the_threshold_is_not_yet_due():
    now = datetime(2026, 1, 1, 12, 0, tzinfo=timezone.utc)
    created_at = now - timedelta(hours=ESCALATION_AFTER_HOURS)
    assert is_escalation_due(created_at, now) is False
