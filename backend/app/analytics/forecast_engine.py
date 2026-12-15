# backend/app/analytics/forecast_engine.py
import calendar
import math
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

# Formulas documented in docs/decisions/ADR-0012-forecast-engine.md (M4-1's literal acceptance
# criterion: "intervalo nunca omitido na UI" — confidence_low/confidence_high are always computed
# and returned together with predicted_value, never independently; see the DB-level CHECK/NOT
# NULL constraints in migration 0037 for the enforcement that makes omitting them impossible).

_VALUE_SCALE = Decimal("0.001")


@dataclass
class MonthlyObservation:
    period: str  # "YYYY-MM"
    value: Decimal


@dataclass
class ForecastPoint:
    period_start: date
    period_end: date
    predicted_value: Decimal
    confidence_low: Decimal
    confidence_high: Decimal


def _ols_trend(values: list[Decimal]) -> tuple[Decimal, Decimal]:
    """Ordinary least squares slope/intercept of `values` against their own index (0, 1, 2, ...).
    Pure Decimal arithmetic — no numpy/scikit-learn dependency (see ADR-0012)."""
    n = len(values)
    xs = [Decimal(i) for i in range(n)]
    sum_x = sum(xs, Decimal("0"))
    sum_y = sum(values, Decimal("0"))
    sum_xy = sum((x * y for x, y in zip(xs, values)), Decimal("0"))
    sum_xx = sum((x * x for x in xs), Decimal("0"))
    denom = n * sum_xx - sum_x * sum_x
    slope = (n * sum_xy - sum_x * sum_y) / denom if denom != 0 else Decimal("0")
    intercept = (sum_y - slope * sum_x) / n
    return slope, intercept


def _seasonal_offsets(
    periods: list[str], trend_fitted: list[Decimal], values: list[Decimal],
) -> dict[int, Decimal]:
    """Average residual (actual - trend) per calendar month-of-year (1-12) — the additive
    seasonal component. A calendar month with zero historical occurrences simply has no entry;
    callers treat a missing key as a zero seasonal effect, never a guessed one."""
    residuals_by_month: dict[int, list[Decimal]] = {}
    for period, fitted, actual in zip(periods, trend_fitted, values):
        month_num = int(period[5:7])
        residuals_by_month.setdefault(month_num, []).append(actual - fitted)
    return {
        month_num: sum(residuals, Decimal("0")) / len(residuals)
        for month_num, residuals in residuals_by_month.items()
    }
