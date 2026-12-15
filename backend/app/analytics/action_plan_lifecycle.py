# backend/app/analytics/action_plan_lifecycle.py
# M5-2: the one legal-transition table every action_plans status write in this phase is checked
# against -- the user-facing routes (start/complete/cancel) and the overdue job alike. `overdue`
# is reachable only by the job (app/jobs/action_plan_overdue.py); no route ever requests it as a
# `new_status`, by construction (no route in this phase passes "overdue" to is_legal_transition).

ACTION_PLAN_STATUSES = ("planned", "in_progress", "completed", "overdue", "cancelled")

_TRANSITIONS: dict[str, frozenset[str]] = {
    "planned": frozenset({"in_progress", "cancelled", "overdue"}),
    "in_progress": frozenset({"completed", "cancelled", "overdue"}),
    "overdue": frozenset({"in_progress", "completed", "cancelled"}),
    "completed": frozenset(),
    "cancelled": frozenset(),
}


def is_legal_transition(current_status: str, new_status: str) -> bool:
    """True iff moving from `current_status` to `new_status` is one of the explicit edges in
    M5-2's state machine. `completed`/`cancelled` are terminal (no outgoing edges at all)."""
    return new_status in _TRANSITIONS.get(current_status, frozenset())
