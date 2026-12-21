"""ADR-0028: resolves an organization's retention_policy JSONB into concrete cutoff datetimes
for the one job that enforces it, app/jobs/data_retention.py. Pure, DB-free -- the job is the
only caller that touches Postgres."""
from datetime import datetime, timedelta

RETENTION_POLICY_KEYS = ("meter_readings_days", "notifications_days")


def resolve_retention_cutoffs(policy: dict, now: datetime) -> dict[str, datetime | None]:
    """Missing/null/non-positive values mean "keep forever" (fail-open, ADR-0028) -- every
    organization created before this phase has retention_policy == {} and must keep working
    exactly as before (nothing is ever deleted for it)."""
    cutoffs: dict[str, datetime | None] = {}
    for key in RETENTION_POLICY_KEYS:
        days = policy.get(key)
        if not isinstance(days, int) or isinstance(days, bool) or days <= 0:
            cutoffs[key] = None
        else:
            cutoffs[key] = now - timedelta(days=days)
    return cutoffs
