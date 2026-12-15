from decimal import Decimal, ROUND_HALF_UP

# Formula documented in docs/decisions/ADR-0010-anomaly-severity-and-impact.md (M3-2's literal
# acceptance criterion: "usa tarifa vigente do site, nao um valor fixo").

_IMPACT_SCALE = Decimal("0.01")


def rate_per_kwh_from_tariff(rates: dict | None) -> Decimal | None:
    """Current R$/kWh from a `tariffs.rates` jsonb payload (`te` + `tusd`, per this codebase's
    own seed example in `test_tariffs_route.py`). Returns None — never 0, never a hardcoded
    default — when the tariff has no rates recorded yet or is missing either component, per
    M3-2's 'nunca um valor fixo' rule: an anomaly's financial impact must come from this site's
    actual registered tariff or be explicitly unavailable, never a guessed number."""
    if not rates:
        return None
    te = rates.get("te")
    tusd = rates.get("tusd")
    if te is None or tusd is None:
        return None
    return Decimal(str(te)) + Decimal(str(tusd))


def estimate_financial_impact(deviation_kwh: Decimal, rates: dict | None) -> Decimal | None:
    """M3-2: `estimated_impact_amount` = |deviation_kwh| x the current R$/kWh rate derived from
    this site's own `utility_account`'s tariff effective at detection time — the caller is
    responsible for passing the correct effective `tariffs.rates` row looked up by date; this
    function never looks up a tariff itself (DB-free, pure, and therefore trivially recalculable/
    auditable, per M3-2's 'impacto recalculavel e auditavel linha a linha'). Returns None when no
    rate is available, so the UI shows 'impacto nao pode ser estimado' instead of a fabricated
    R$ 0,00."""
    rate = rate_per_kwh_from_tariff(rates)
    if rate is None:
        return None
    return (abs(deviation_kwh) * rate).quantize(_IMPACT_SCALE, rounding=ROUND_HALF_UP)
