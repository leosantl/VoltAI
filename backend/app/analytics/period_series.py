from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass
class PeriodPoint:
    period: str  # "YYYY-MM"
    value: Decimal | None
    has_data: bool


def _month_sequence(start: date, end: date) -> list[str]:
    """Every "YYYY-MM" label from start's month through end's month, inclusive."""
    labels: list[str] = []
    year, month = start.year, start.month
    while (year, month) <= (end.year, end.month):
        labels.append(f"{year:04d}-{month:02d}")
        month += 1
        if month > 12:
            month = 1
            year += 1
    return labels


def build_period_series(
    values_by_month: dict[str, Decimal], start: date, end: date,
) -> list[PeriodPoint]:
    """Walks every calendar month in [start, end] and emits one PeriodPoint per month. A month
    with no matching key in `values_by_month` becomes value=None, has_data=False — a visible gap.
    Never substitutes 0, never averages/interpolates from neighboring months (M1-4's acceptance
    criterion: "nunca interpolado quando faltam leituras... mostra gap visível")."""
    return [
        PeriodPoint(period=label, value=values_by_month.get(label), has_data=label in values_by_month)
        for label in _month_sequence(start, end)
    ]


def shift_period_back(start: date, end: date) -> tuple[date, date]:
    """Returns the window of the same number of months immediately preceding [start, end], for
    the "período anterior" toggle — e.g. (2026-01, 2026-06) -> (2025-07, 2025-12). The caller
    re-queries real rows for this window; it is never derived by formula from the current
    window's own values (that would be a form of interpolation, which M1-4 forbids)."""
    months = len(_month_sequence(start, end))
    end_year, end_month = start.year, start.month - 1
    if end_month == 0:
        end_month = 12
        end_year -= 1
    new_end = date(end_year, end_month, 1)

    year, month = new_end.year, new_end.month
    for _ in range(months - 1):
        month -= 1
        if month == 0:
            month = 12
            year -= 1
    new_start = date(year, month, 1)
    return new_start, new_end
