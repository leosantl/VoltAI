"""M8-3/ADR-0021: whether an integration has gone too long without a heartbeat. Pure comparison
only -- the caller (app/jobs/integration_polling.py) decides what to do about it (flip
health_status, create a Notification). The absence of data is itself the signal this function
exists to surface as a first-class event (Jornada 6's own acceptance criterion), never silently
read as "zero consumption"."""
from datetime import datetime

HEARTBEAT_METHODOLOGY_VERSION = "heartbeat.v1"

# A documented, revisable "round number" threshold (ADR-0010's own philosophy), not this phase's
# own polling cadence: an integration with no reading in this many seconds is considered down.
HEARTBEAT_STALE_AFTER_SECONDS = 900  # 15 minutes


def is_integration_stale(last_heartbeat_at: datetime | None, now: datetime) -> bool:
    """True when `last_heartbeat_at` is None (never once heartbeated) or at least
    HEARTBEAT_STALE_AFTER_SECONDS old. Both datetimes must be timezone-aware when not None --
    mirrors is_eligible_for_verification's own "never silently assume a timezone" discipline."""
    if last_heartbeat_at is None:
        return True
    return (now - last_heartbeat_at).total_seconds() >= HEARTBEAT_STALE_AFTER_SECONDS
