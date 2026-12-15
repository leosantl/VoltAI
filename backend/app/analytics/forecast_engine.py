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


_MIN_HISTORY_MONTHS = 6
_CONFIDENCE_Z = Decimal("1.96")  # ~95% two-sided interval around the fitted trend+seasonal value
FORECAST_METHODOLOGY_VERSION = "linear_seasonal.v1"


def _month_end(period_start: date) -> date:
    last_day = calendar.monthrange(period_start.year, period_start.month)[1]
    return date(period_start.year, period_start.month, last_day)


def _period_bounds(label: str) -> tuple[date, date]:
    year, month = int(label[:4]), int(label[5:7])
    start = date(year, month, 1)
    return start, _month_end(start)


def _month_label_add(label: str, n: int) -> str:
    year, month = int(label[:4]), int(label[5:7])
    total = year * 12 + (month - 1) + n
    new_year, new_month = divmod(total, 12)
    return f"{new_year:04d}-{new_month + 1:02d}"


def forecast_monthly_series(
    history: list[MonthlyObservation], periods_ahead: int,
) -> list[ForecastPoint]:
    """M4-1: linear trend + additive month-of-year seasonal offset, with a ~95% confidence band
    from the in-sample residual standard error (ADR-0012). Never forecasts without at least
    `_MIN_HISTORY_MONTHS` of history — no opinion without enough data, the same discipline Fase 6's
    detectors established for their own trailing baselines. `confidence_low`/`confidence_high` are
    always computed together with `predicted_value` in the same return value — there is no code
    path that returns one without the other."""
    if len(history) < _MIN_HISTORY_MONTHS:
        return []

    ordered = sorted(history, key=lambda o: o.period)
    periods = [o.period for o in ordered]
    values = [o.value for o in ordered]
    n = len(values)

    slope, intercept = _ols_trend(values)
    trend_fitted = [intercept + slope * Decimal(i) for i in range(n)]
    seasonal = _seasonal_offsets(periods, trend_fitted, values)

    # NOTE (deviation from the plan's literal code, see ADR-0012): the confidence band is derived
    # from the *trend-only* residuals (value - trend_fitted), not the trend+seasonal residuals.
    # `_seasonal_offsets` is the average residual per calendar month, so whenever a calendar month
    # has few occurrences (minimally: exactly one, which is unavoidable with only
    # `_MIN_HISTORY_MONTHS` = 6 months of distinct-month history) the seasonal offset exactly
    # equals that month's trend residual, making the trend+seasonal residual identically zero —
    # collapsing the confidence band to zero width even for a visibly noisy series. Seasonal
    # offsets are a deterministic adjustment to the central estimate, not a source of modeled
    # uncertainty, so they must not be subtracted before measuring residual noise.
    residuals = [values[i] - trend_fitted[i] for i in range(n)]
    variance = sum((r * r for r in residuals), Decimal("0")) / n
    rmse = Decimal(str(math.sqrt(float(variance)))) if variance > 0 else Decimal("0")
    half_width = (_CONFIDENCE_Z * rmse).quantize(_VALUE_SCALE, rounding=ROUND_HALF_UP)

    last_label = periods[-1]
    points: list[ForecastPoint] = []
    for step in range(1, periods_ahead + 1):
        label = _month_label_add(last_label, step)
        x = Decimal(n - 1 + step)
        month_num = int(label[5:7])
        predicted = (intercept + slope * x + seasonal.get(month_num, Decimal("0"))).quantize(
            _VALUE_SCALE, rounding=ROUND_HALF_UP)
        period_start, period_end = _period_bounds(label)
        points.append(ForecastPoint(
            period_start=period_start, period_end=period_end, predicted_value=predicted,
            confidence_low=(predicted - half_width).quantize(_VALUE_SCALE, rounding=ROUND_HALF_UP),
            confidence_high=(predicted + half_width).quantize(_VALUE_SCALE, rounding=ROUND_HALF_UP),
        ))
    return points


def aggregate_annual_forecast(monthly_points: list[ForecastPoint]) -> ForecastPoint:
    """M4-1's 'anual' horizon: sums the monthly predicted values, propagating the confidence band
    under a simplifying (documented in ADR-0012) independence assumption across months: the
    annual half-width is sqrt(sum of squared monthly half-widths), not a plain sum — this likely
    understates the true annual uncertainty if month-to-month errors are correlated (e.g. a
    persistent seasonal mis-estimate), a known, documented limitation, not an oversight. Never
    called with an empty list — callers only invoke it after `forecast_monthly_series` returned at
    least one point."""
    if not monthly_points:
        raise ValueError("cannot aggregate an empty list of monthly forecast points")
    predicted = sum((p.predicted_value for p in monthly_points), Decimal("0"))
    half_widths_sq = sum(
        ((p.confidence_high - p.predicted_value) ** 2 for p in monthly_points), Decimal("0")
    )
    half_width = Decimal(str(math.sqrt(float(half_widths_sq))))
    return ForecastPoint(
        period_start=monthly_points[0].period_start, period_end=monthly_points[-1].period_end,
        predicted_value=predicted.quantize(_VALUE_SCALE, rounding=ROUND_HALF_UP),
        confidence_low=(predicted - half_width).quantize(_VALUE_SCALE, rounding=ROUND_HALF_UP),
        confidence_high=(predicted + half_width).quantize(_VALUE_SCALE, rounding=ROUND_HALF_UP),
    )
