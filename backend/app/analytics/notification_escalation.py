from datetime import datetime

ESCALATION_AFTER_HOURS = 4  # ADR-0025: a documented, revisable "round number" (ADR-0010's own
# philosophy) -- deliberately faster than Fase 8's daily action-plan-overdue check and distinct
# from Fase 10's 15-minute heartbeat threshold; a critical, unacknowledged alert warrants its own,
# faster backstop.


def is_escalation_due(created_at: datetime, now: datetime) -> bool:
    """M9-2: a critical notification still `status='sent'` for longer than
    ESCALATION_AFTER_HOURS is due for escalation. Strictly greater-than -- exactly at the
    threshold is not yet due, mirroring `is_integration_stale`'s own boundary convention."""
    return (now - created_at).total_seconds() > ESCALATION_AFTER_HOURS * 3600
