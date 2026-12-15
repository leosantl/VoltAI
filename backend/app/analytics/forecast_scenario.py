# backend/app/analytics/forecast_scenario.py
from decimal import Decimal, ROUND_HALF_UP
from app.analytics.forecast_engine import MonthlyObservation

# M4-2: a scenario adjustment is applied to the BASE history before refitting, never to the
# fitted forecast points themselves — refitting on adjusted history keeps the seasonal/trend
# decomposition internally consistent with the adjusted numbers. Documented in
# docs/decisions/ADR-0013-scenario-simulation-model.md.

SCENARIO_NIGHT_REDUCTION_METHODOLOGY_VERSION = "night_consumption_reduction.v1"
_SCALE = Decimal("0.001")


def apply_night_consumption_reduction(
    history: list[MonthlyObservation],
    night_share_by_month: dict[str, Decimal],
    reduction_pct: Decimal,
) -> list[MonthlyObservation]:
    """Scales each historical month's total down by `night_share * reduction_pct`, where
    `night_share` is the fraction of that month's consumption that fell in night hours (reusing
    Fase 6's `night_hours_from_operating_hours` concept for what counts as "noturno", computed by
    the caller from real `meter_readings`). A month with no entry in `night_share_by_month` (no
    meter_readings available to compute it) is returned unchanged — no guessed adjustment, same
    discipline every other motor in this codebase applies to missing data."""
    adjusted: list[MonthlyObservation] = []
    for obs in history:
        share = night_share_by_month.get(obs.period)
        if share is None:
            adjusted.append(obs)
            continue
        factor = Decimal("1") - (share * reduction_pct / Decimal("100"))
        adjusted.append(MonthlyObservation(
            period=obs.period, value=(obs.value * factor).quantize(_SCALE, rounding=ROUND_HALF_UP)
        ))
    return adjusted
