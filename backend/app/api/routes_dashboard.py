import uuid
from datetime import date
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.analytics.period_series import PeriodPoint, build_period_series, shift_period_back
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.energy_bill import EnergyBill
from app.models.meter import Meter
from app.models.site import Site
from app.models.utility_account import UtilityAccount

router = APIRouter(tags=["dashboard"])


def _month_start(d: date) -> date:
    return date(d.year, d.month, 1)


def _month_end_exclusive(d: date) -> date:
    return date(d.year + 1, 1, 1) if d.month == 12 else date(d.year, d.month + 1, 1)


def _default_window(months: int = 6) -> tuple[date, date]:
    today = date.today()
    end = _month_start(today)
    year, month = end.year, end.month - (months - 1)
    while month <= 0:
        month += 12
        year -= 1
    return date(year, month, 1), end


def _resolve_window(start: date | None, end: date | None) -> tuple[date, date]:
    if start is not None and end is not None:
        return _month_start(start), _month_start(end)
    return _default_window()


def _points_to_dicts(points: list[PeriodPoint]) -> list[dict]:
    return [
        {"period": p.period, "consumption_kwh": str(p.value) if p.value is not None else None,
         "has_data": p.has_data}
        for p in points
    ]


async def _get_site_or_404(db: AsyncSession, organization_id: uuid.UUID, site_id: uuid.UUID) -> Site:
    site = (await db.execute(
        select(Site).where(Site.id == site_id, Site.organization_id == organization_id)
    )).scalar_one_or_none()
    if site is None:
        raise HTTPException(status_code=404, detail="site not found")
    return site


async def _meter_count(db: AsyncSession, site_id: uuid.UUID, meter_type: str | None = None) -> int:
    query = select(func.count()).select_from(Meter).where(Meter.site_id == site_id)
    if meter_type is not None:
        query = query.where(Meter.meter_type == meter_type)
    return (await db.execute(query)).scalar_one()


async def _audited_consumption_by_month(
    db: AsyncSession, organization_id: uuid.UUID, site_id: uuid.UUID, start: date, end: date,
) -> dict[str, Decimal]:
    # NOTE: `func.to_char(...)` is built once and reused in both the SELECT and GROUP BY clauses.
    # Building it twice (as the plan's literal snippet did) produces two separate bound parameters
    # for the same "YYYY-MM" literal; PostgreSQL then treats them as two different expressions and
    # rejects the query with "column ... must appear in the GROUP BY clause" even though the two
    # calls are textually identical. Reusing the same expression object makes SQLAlchemy emit the
    # same bind parameter for both clauses, which PostgreSQL recognizes as one expression.
    month_label = func.to_char(EnergyBill.reference_month, "YYYY-MM")
    rows = (await db.execute(
        select(month_label, func.sum(EnergyBill.total_consumption))
        .join(UtilityAccount, UtilityAccount.id == EnergyBill.utility_account_id)
        .where(
            UtilityAccount.site_id == site_id,
            EnergyBill.organization_id == organization_id,
            EnergyBill.status == "audited",
            EnergyBill.reference_month >= start,
            EnergyBill.reference_month < _month_end_exclusive(end),
        )
        .group_by(month_label)
    )).all()
    return {label: total for label, total in rows}


@router.get("/dashboard/consumption")
async def get_consumption_dashboard(
    site_id: uuid.UUID,
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    session: dict = Depends(require_permission("dashboard.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    await _get_site_or_404(db, organization_id, site_id)

    if await _meter_count(db, site_id) == 0:
        return {"site_id": str(site_id), "is_empty": True, "current_period": [], "previous_period": []}

    window_start, window_end = _resolve_window(start, end)
    previous_start, previous_end = shift_period_back(window_start, window_end)

    current_values = await _audited_consumption_by_month(db, organization_id, site_id, window_start, window_end)
    previous_values = await _audited_consumption_by_month(db, organization_id, site_id, previous_start, previous_end)

    return {
        "site_id": str(site_id),
        "is_empty": False,
        "current_period": _points_to_dicts(build_period_series(current_values, window_start, window_end)),
        "previous_period": _points_to_dicts(build_period_series(previous_values, previous_start, previous_end)),
    }
