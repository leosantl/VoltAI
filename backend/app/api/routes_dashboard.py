import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.analytics.kpi import cost_per_kwh, kwh_per_m2, kwh_per_occupant
from app.analytics.period_series import PeriodPoint, build_period_series, shift_period_back
from app.analytics.ranking import SiteMetric, rank_sites_by_cost
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.energy_bill import EnergyBill
from app.models.meter import Meter
from app.models.meter_reading import MeterReading
from app.models.region import Region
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


async def _reading_sum_by_month(
    db: AsyncSession, organization_id: uuid.UUID, meter_id: uuid.UUID, start: date, end: date,
) -> dict[str, Decimal]:
    start_dt = datetime(start.year, start.month, start.day, tzinfo=timezone.utc)
    end_exclusive = _month_end_exclusive(end)
    end_dt = datetime(end_exclusive.year, end_exclusive.month, end_exclusive.day, tzinfo=timezone.utc)
    # NOTE: same fix as `_audited_consumption_by_month` above — build `func.to_char(...)` once and
    # reuse the same expression object in both SELECT and GROUP BY, or Postgres raises a
    # GroupingError because two textually-identical-but-separately-built calls bind as two
    # distinct expressions.
    month_label = func.to_char(MeterReading.ts, "YYYY-MM")
    rows = (await db.execute(
        select(month_label, func.sum(MeterReading.value))
        .where(
            MeterReading.meter_id == meter_id,
            MeterReading.organization_id == organization_id,
            MeterReading.ts >= start_dt,
            MeterReading.ts < end_dt,
        )
        .group_by(month_label)
    )).all()
    return {label: total for label, total in rows}


@router.get("/dashboard/consumption/equipment")
async def get_equipment_consumption_dashboard(
    site_id: uuid.UUID,
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    session: dict = Depends(require_permission("dashboard.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    await _get_site_or_404(db, organization_id, site_id)

    equipment_meters = (await db.execute(
        select(Meter).where(Meter.site_id == site_id, Meter.meter_type == "equipment")
    )).scalars().all()
    if not equipment_meters:
        return {"site_id": str(site_id), "is_empty": True, "equipment": []}

    window_start, window_end = _resolve_window(start, end)
    previous_start, previous_end = shift_period_back(window_start, window_end)

    equipment_payload = []
    for meter in equipment_meters:
        current_values = await _reading_sum_by_month(db, organization_id, meter.id, window_start, window_end)
        previous_values = await _reading_sum_by_month(db, organization_id, meter.id, previous_start, previous_end)
        equipment_payload.append({
            "meter_id": str(meter.id),
            "serial_number": meter.serial_number,
            "current_period": _points_to_dicts(build_period_series(current_values, window_start, window_end)),
            "previous_period": _points_to_dicts(build_period_series(previous_values, previous_start, previous_end)),
        })

    return {"site_id": str(site_id), "is_empty": False, "equipment": equipment_payload}


def _empty_kpis(site_id: uuid.UUID) -> dict:
    return {"site_id": str(site_id), "is_empty": True, "total_consumption_kwh": None,
            "total_cost_amount": None, "kwh_per_m2": None, "kwh_per_occupant": None,
            "cost_per_kwh": None}


@router.get("/dashboard/kpis")
async def get_site_kpis(
    site_id: uuid.UUID,
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    session: dict = Depends(require_permission("dashboard.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    site = await _get_site_or_404(db, organization_id, site_id)

    if await _meter_count(db, site_id) == 0:
        return _empty_kpis(site_id)

    window_start, window_end = _resolve_window(start, end)
    total_consumption, total_cost = (await db.execute(
        select(func.sum(EnergyBill.total_consumption), func.sum(EnergyBill.total_amount))
        .join(UtilityAccount, UtilityAccount.id == EnergyBill.utility_account_id)
        .where(
            UtilityAccount.site_id == site_id,
            EnergyBill.organization_id == organization_id,
            EnergyBill.status == "audited",
            EnergyBill.reference_month >= window_start,
            EnergyBill.reference_month < _month_end_exclusive(window_end),
        )
    )).one()

    if total_consumption is None:
        return _empty_kpis(site_id)

    occupant_kwh = kwh_per_occupant(total_consumption, site.occupancy_profile)
    kwh_cost = cost_per_kwh(total_cost, total_consumption)
    return {
        "site_id": str(site_id), "is_empty": False,
        "total_consumption_kwh": str(total_consumption), "total_cost_amount": str(total_cost),
        "kwh_per_m2": str(kwh_per_m2(total_consumption, site.area_m2)),
        "kwh_per_occupant": str(occupant_kwh) if occupant_kwh is not None else None,
        "cost_per_kwh": str(kwh_cost) if kwh_cost is not None else None,
    }


async def _site_totals(
    db: AsyncSession, organization_id: uuid.UUID, site_id: uuid.UUID, start: date, end: date,
) -> tuple[Decimal | None, Decimal | None]:
    return (await db.execute(
        select(func.sum(EnergyBill.total_consumption), func.sum(EnergyBill.total_amount))
        .join(UtilityAccount, UtilityAccount.id == EnergyBill.utility_account_id)
        .where(
            UtilityAccount.site_id == site_id,
            EnergyBill.organization_id == organization_id,
            EnergyBill.status == "audited",
            EnergyBill.reference_month >= start,
            EnergyBill.reference_month < _month_end_exclusive(end),
        )
    )).one()


@router.get("/dashboard/portfolio")
async def get_portfolio_dashboard(
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    session: dict = Depends(require_permission("dashboard.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    sites = (await db.execute(select(Site).where(Site.organization_id == organization_id))).scalars().all()
    if not sites:
        return {"is_empty": True, "regions": []}

    window_start, window_end = _resolve_window(start, end)
    regions = (await db.execute(select(Region).where(Region.organization_id == organization_id))).scalars().all()
    region_by_id = {r.id: r for r in regions}

    buckets: dict[uuid.UUID | None, list[dict]] = {}
    for site in sites:
        total_consumption, total_cost = await _site_totals(db, organization_id, site.id, window_start, window_end)
        buckets.setdefault(site.region_id, []).append({
            "id": str(site.id), "name": site.name, "type": site.type,
            "total_consumption_kwh": str(total_consumption) if total_consumption is not None else None,
            "total_cost_amount": str(total_cost) if total_cost is not None else None,
        })

    region_payload = [
        {
            "id": str(region_id) if region_id is not None else None,
            "name": region_by_id[region_id].name if region_id in region_by_id else "Sem região",
            "sites": site_rows,
        }
        for region_id, site_rows in buckets.items()
    ]
    return {"is_empty": False, "regions": region_payload}


@router.get("/dashboard/executive")
async def get_executive_dashboard(
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    session: dict = Depends(require_permission("dashboard.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    sites = (await db.execute(select(Site).where(Site.organization_id == organization_id))).scalars().all()
    if not sites:
        return {"is_empty": True, "ranking": [], "total_cost_amount": None, "total_consumption_kwh": None}

    window_start, window_end = _resolve_window(start, end)
    metrics: list[SiteMetric] = []
    for site in sites:
        total_consumption, total_cost = await _site_totals(db, organization_id, site.id, window_start, window_end)
        if total_consumption is not None and total_cost is not None:
            metrics.append(SiteMetric(site_id=str(site.id), site_name=site.name,
                                       total_cost_amount=total_cost, total_consumption_kwh=total_consumption))

    if not metrics:
        return {"is_empty": True, "ranking": [], "total_cost_amount": None, "total_consumption_kwh": None}

    ranked = rank_sites_by_cost(metrics)
    total_cost_amount = sum((m.total_cost_amount for m in metrics), Decimal("0"))
    total_consumption_kwh = sum((m.total_consumption_kwh for m in metrics), Decimal("0"))

    return {
        "is_empty": False,
        "ranking": [
            {"rank": r.rank, "site_id": r.site_id, "site_name": r.site_name,
             "total_cost_amount": str(r.total_cost_amount),
             "total_consumption_kwh": str(r.total_consumption_kwh),
             "cost_per_kwh": str(r.cost_per_kwh) if r.cost_per_kwh is not None else None}
            for r in ranked
        ],
        "total_cost_amount": str(total_cost_amount),
        "total_consumption_kwh": str(total_consumption_kwh),
    }
