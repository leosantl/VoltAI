from app.analytics.notification_mute import validate_mute_request


def test_muting_low_never_requires_confirmation():
    result = validate_mute_request(current=[], requested=["low"], confirm_critical_mute=False)
    assert result.allowed is True
    assert result.muted_severities == ["low"]


def test_muting_warning_never_requires_confirmation():
    result = validate_mute_request(current=[], requested=["warning"], confirm_critical_mute=False)
    assert result.allowed is True


def test_muting_critical_without_confirmation_is_rejected():
    result = validate_mute_request(current=[], requested=["critical"], confirm_critical_mute=False)
    assert result.allowed is False
    assert "confirm" in result.reason.lower()


def test_muting_critical_with_confirmation_is_allowed():
    result = validate_mute_request(current=[], requested=["critical"], confirm_critical_mute=True)
    assert result.allowed is True
    assert result.muted_severities == ["critical"]


def test_unmuting_critical_never_requires_confirmation():
    # Removing 'critical' from an already-muted set makes it LESS silenced, not more --
    # confirmation is only required when critical is being ADDED, never when it is being removed.
    result = validate_mute_request(current=["critical"], requested=[], confirm_critical_mute=False)
    assert result.allowed is True
    assert result.muted_severities == []


def test_rejects_an_unknown_severity():
    result = validate_mute_request(current=[], requested=["bogus"], confirm_critical_mute=False)
    assert result.allowed is False
