from decimal import Decimal

# M6-1: the IPMVP_A ("whole-facility," historical) baseline is the sum of audited monthly
# consumption over the baseline window -- deterministic, no ML, per architecture.md section 7's
# own "motor" contract. V1 implements only IPMVP_A (this plan's Assumption 11); the other three
# enum values exist purely for forward schema compatibility.

BASELINE_METHODOLOGY_VERSION = "baseline_calculation.v1"
DEFAULT_BASELINE_METHOD = "IPMVP_A"
VALID_BASELINE_METHODS = ("IPMVP_A", "IPMVP_B", "IPMVP_C", "IPMVP_D")

# The baseline window is always exactly this many calendar months immediately before the action
# plan's creation timestamp (Assumption 7) -- a documented, revisable, "round, memorable" window,
# deliberately matching ADR-0016's own 3-month comparison window, not a statistically fitted one.
BASELINE_WINDOW_MONTHS = 3


def compute_baseline_consumption(monthly_consumptions: list[Decimal]) -> Decimal | None:
    """Sums the audited per-bill consumption values the caller already fetched for the baseline
    window. Returns None -- never a guessed 0.000 -- when the site has no audited bills at all in
    that window (a brand-new site, or one whose bills are still `imported`/`under_review`)."""
    if not monthly_consumptions:
        return None
    if any(v < 0 for v in monthly_consumptions):
        raise ValueError("audited consumption values must not be negative")
    return sum(monthly_consumptions, Decimal("0"))


def validate_baseline_method(method: str) -> str:
    """V1 only ever calls this with DEFAULT_BASELINE_METHOD (Assumption 11), but the check still
    exists so a future caller can never silently persist an unrecognized value that would fail
    only much later, at the database's own CHECK constraint, with a less specific error."""
    if method not in VALID_BASELINE_METHODS:
        raise ValueError(f"unknown baseline method: {method!r}")
    return method
