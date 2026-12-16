import uuid
from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.analytics.benchmarking import SiteBenchmarkInput, compare_comparable_sites
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.energy_bill import EnergyBill
from app.models.site import Site
from app.models.utility_account import UtilityAccount

router = APIRouter(tags=["benchmarking"])


@router.get("/benchmarking")
async def get_benchmarking(
    session: dict = Depends(require_permission("benchmarking.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    sites = (await db.execute(select(Site).where(Site.organization_id == organization_id))).scalars().all()
    inputs = []
    for site in sites:
        total_consumption = (await db.execute(
            select(func.sum(EnergyBill.total_consumption))
            .join(UtilityAccount, UtilityAccount.id == EnergyBill.utility_account_id)
            .where(UtilityAccount.site_id == site.id, EnergyBill.status == "audited")
        )).scalar_one() or 0
        inputs.append(SiteBenchmarkInput(
            site_id=str(site.id), site_name=site.name, site_type=site.type,
            area_m2=site.area_m2, total_consumption_kwh=total_consumption,
            occupancy_profile=site.occupancy_profile))

    result = compare_comparable_sites(inputs)
    return {
        "groups": [
            {"site_type": g.site_type,
             "ranked": [{"rank": r.rank, "site_id": r.site_id, "site_name": r.site_name,
                         "kwh_per_m2": str(r.kwh_per_m2)} for r in g.ranked]}
            for g in result.groups
        ],
        "excluded": [{"site_id": e.site_id, "site_name": e.site_name, "reason": e.reason}
                      for e in result.excluded],
    }
