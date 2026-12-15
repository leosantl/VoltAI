# backend/app/analytics/efficiency_scoring.py
from decimal import Decimal, ROUND_HALF_UP

# M5-1: priority_score = impacto x confianca x facilidade, each factor normalized into [0, 1]
# before multiplying by 100. Formula and constants documented in
# docs/decisions/ADR-0015-efficiency-scoring-formula.md. `architecture.md` section 7 names this
# the "Efficiency Scoring" motor: deterministic ranking, no ML, no new dependency.

# A monthly savings estimate at or above this amount normalizes to the maximum impact factor
# (1.0) -- a documented, revisable "high impact" reference, not a statistically fitted cutoff
# (same philosophy as ADR-0010's severity thresholds).
IMPACT_REFERENCE_AMOUNT = Decimal("5000.00")

# "Facilidade de implementacao" is accepted only as a request-time input (ADR-0015) -- it is
# never a stored column. These are the only three recognized values and their fixed weights.
EASE_WEIGHTS = {
    "easy": Decimal("1.0"),
    "medium": Decimal("0.6"),
    "hard": Decimal("0.3"),
}

EFFICIENCY_SCORING_METHODOLOGY_VERSION = "efficiency_scoring.v1"


def normalize_impact(estimated_savings_amount: Decimal) -> Decimal:
    """`impacto` in [0, 1]: linear up to IMPACT_REFERENCE_AMOUNT, capped at 1 beyond it. Never
    accepts a negative amount -- a recommendation's estimated savings is a magnitude, not a
    signed deviation (unlike an anomaly's deviation_kwh)."""
    if estimated_savings_amount < 0:
        raise ValueError("estimated_savings_amount must not be negative")
    return min(Decimal("1"), estimated_savings_amount / IMPACT_REFERENCE_AMOUNT).quantize(
        Decimal("0.0001"), rounding=ROUND_HALF_UP)


def ease_weight(ease_of_implementation: str) -> Decimal:
    """`facilidade` in {1.0, 0.6, 0.3}, keyed by the one request-time enum this phase defines."""
    try:
        return EASE_WEIGHTS[ease_of_implementation]
    except KeyError:
        raise ValueError(f"unknown ease_of_implementation: {ease_of_implementation!r}")


def compute_priority_score(
    estimated_savings_amount: Decimal, confidence: Decimal, ease_of_implementation: str,
) -> Decimal:
    """M5-1's deterministic, documented, hand-verifiable formula:
    `priority_score = impacto x confianca x facilidade x 100`, quantized to 3 decimal places
    (fits numeric(6,3): the formula's own output range is always [0, 100], well inside
    numeric(6,3)'s +-999.999 capacity). `confidence` is passed through as-is: it is already the
    same [0, 1] field every prior phase's motors use."""
    impacto = normalize_impact(estimated_savings_amount)
    facilidade = ease_weight(ease_of_implementation)
    raw = impacto * confidence * facilidade * 100
    return raw.quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
