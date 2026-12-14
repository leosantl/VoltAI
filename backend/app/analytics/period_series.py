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
