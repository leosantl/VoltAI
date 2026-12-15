# backend/app/analytics/intervention_comparison.py
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP

# M5-3: a computed-on-read comparison, never a stored column (ADR-0016). Always labeled
# "estimado, não confirmado" -- the backlog's own gating word is "verificada" (M5-3's acceptance
# criterion: "comparação só é exibida como 'verificada' após processo do Módulo 6"); this label is
# a literal, deliberate reminder never to use that word (or any inflection sharing its "verificad"
# stem) here.
#
# NOTE (deviation from the plan's literal code, see ADR-0016): the plan's literal label was
# "estimado, não verificado" -- which itself contains the "verificad" stem it was trying to avoid
# ("não verificado" is still, textually, "verificado"). That defeats the whole point of the label:
# a future grep/search for the gating word "verificado"/"verificada" would wrongly surface this
# phase's own estimate as if it had been through Módulo 6's M&V process. "não confirmado" conveys
# the same "not yet verified" meaning without ever containing the reserved stem.

ESTIMATED_NOT_VERIFIED_LABEL = "estimado, não confirmado"


@dataclass
class InterventionComparison:
    baseline_consumption_kwh: Decimal
    post_consumption_kwh: Decimal
    change_pct: Decimal | None  # None when baseline_consumption_kwh is 0 (cannot divide)
    label: str


def compare_before_after(baseline_kwh: Decimal, post_kwh: Decimal) -> InterventionComparison:
    """Pure arithmetic only -- the caller (app/api/routes_action_plans.py) is responsible for
    summing audited energy_bills for the correct baseline/post windows before calling this."""
    if baseline_kwh == 0:
        change_pct = None
    else:
        change_pct = ((post_kwh - baseline_kwh) / baseline_kwh * 100).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP)
    return InterventionComparison(
        baseline_consumption_kwh=baseline_kwh, post_consumption_kwh=post_kwh,
        change_pct=change_pct, label=ESTIMATED_NOT_VERIFIED_LABEL,
    )
