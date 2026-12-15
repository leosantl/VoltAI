from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

SAVINGS_METHODOLOGY_VERSION = "savings_calculation.v1"

# M6-3/ADR-0019: how long after an action_plan's completed_at before its estimated
# savings_measurements row becomes eligible for the verification job to recompute it as
# "verified." A documented, revisable, round number (same ADR-0010/ADR-0016 philosophy), chosen
# to match the measurement window's own 3-calendar-month length (Assumption 9) -- "about 3
# months" of post-intervention billing should, by then, actually exist.
VERIFICATION_ELIGIBILITY_DAYS = 90


def compute_savings(reference_consumption: Decimal, actual_consumption: Decimal) -> Decimal:
    """estimated_savings/verified_savings = reference (baseline, or adjusted baseline when M6-2's
    adjustment was provided) minus actual. Can be negative -- a real consumption increase is
    reported as a real negative number, never clamped to zero (the same "report what happened,
    don't flatter it" discipline every other motor in this codebase already follows)."""
    return (reference_consumption - actual_consumption).quantize(
        Decimal("0.001"), rounding=ROUND_HALF_UP)


def is_eligible_for_verification(completed_at: datetime, now: datetime) -> bool:
    """Pure comparison only -- the caller (the verification job, Task 15) is responsible for the
    DB query that decides WHICH savings_measurements rows this is even checked against (those
    still `savings_type == "estimated"`). `completed_at`/`now` must both be timezone-aware
    (action_plans.completed_at is stored tz-aware; naive/aware comparisons raise TypeError, which
    is the correct failure mode here -- never silently assume a timezone)."""
    return (now - completed_at).days >= VERIFICATION_ELIGIBILITY_DAYS
