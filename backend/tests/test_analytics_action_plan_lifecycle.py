# backend/tests/test_analytics_action_plan_lifecycle.py
from app.analytics.action_plan_lifecycle import is_legal_transition, ACTION_PLAN_STATUSES


def test_planned_can_move_to_in_progress_cancelled_or_overdue():
    assert is_legal_transition("planned", "in_progress") is True
    assert is_legal_transition("planned", "cancelled") is True
    assert is_legal_transition("planned", "overdue") is True
    assert is_legal_transition("planned", "completed") is False


def test_in_progress_can_move_to_completed_cancelled_or_overdue():
    assert is_legal_transition("in_progress", "completed") is True
    assert is_legal_transition("in_progress", "cancelled") is True
    assert is_legal_transition("in_progress", "overdue") is True
    assert is_legal_transition("in_progress", "planned") is False


def test_overdue_can_resume_to_in_progress_or_be_closed():
    assert is_legal_transition("overdue", "in_progress") is True
    assert is_legal_transition("overdue", "completed") is True
    assert is_legal_transition("overdue", "cancelled") is True
    assert is_legal_transition("overdue", "planned") is False


def test_completed_and_cancelled_are_terminal():
    for status in ACTION_PLAN_STATUSES:
        assert is_legal_transition("completed", status) is False
        assert is_legal_transition("cancelled", status) is False


def test_a_status_never_transitions_to_itself():
    for status in ACTION_PLAN_STATUSES:
        assert is_legal_transition(status, status) is False
