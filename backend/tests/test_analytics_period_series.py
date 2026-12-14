from datetime import date
from decimal import Decimal


def test_build_period_series_returns_every_month_with_real_values_when_complete():
    from app.analytics.period_series import build_period_series

    values = {"2026-01": Decimal("100.000"), "2026-02": Decimal("150.000"), "2026-03": Decimal("120.000")}
    points = build_period_series(values, date(2026, 1, 1), date(2026, 3, 1))

    assert [p.period for p in points] == ["2026-01", "2026-02", "2026-03"]
    assert [p.value for p in points] == [Decimal("100.000"), Decimal("150.000"), Decimal("120.000")]
    assert all(p.has_data for p in points)


def test_build_period_series_never_interpolates_a_missing_month():
    from app.analytics.period_series import build_period_series

    values = {"2026-01": Decimal("100.000"), "2026-03": Decimal("120.000")}  # 2026-02 missing
    points = build_period_series(values, date(2026, 1, 1), date(2026, 3, 1))

    assert len(points) == 3
    gap = points[1]
    assert gap.period == "2026-02"
    assert gap.value is None
    assert gap.has_data is False


def test_build_period_series_spans_a_year_boundary():
    from app.analytics.period_series import build_period_series

    points = build_period_series({}, date(2025, 11, 1), date(2026, 2, 1))
    assert [p.period for p in points] == ["2025-11", "2025-12", "2026-01", "2026-02"]
    assert all(not p.has_data for p in points)


def test_shift_period_back_returns_immediately_preceding_window_of_same_length():
    from app.analytics.period_series import shift_period_back

    prev_start, prev_end = shift_period_back(date(2026, 1, 1), date(2026, 6, 1))
    assert (prev_start, prev_end) == (date(2025, 7, 1), date(2025, 12, 1))


def test_shift_period_back_handles_a_single_month_window():
    from app.analytics.period_series import shift_period_back

    prev_start, prev_end = shift_period_back(date(2026, 1, 1), date(2026, 1, 1))
    assert (prev_start, prev_end) == (date(2025, 12, 1), date(2025, 12, 1))
