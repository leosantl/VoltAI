import argparse
import asyncio
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.jobs.data_retention import enforce_retention_for_organization
from app.models.organization import Organization


async def main(organization_id: str | None) -> None:
    if organization_id is not None:
        org_ids = [organization_id]
    else:
        async with AsyncSessionLocal() as session:
            org_ids = [str(o.id) for o in (await session.execute(select(Organization))).scalars().all()]

    totals = {"meter_readings": 0, "notifications": 0}
    for org_id in org_ids:
        deleted = await enforce_retention_for_organization(org_id)
        totals["meter_readings"] += deleted["meter_readings"]
        totals["notifications"] += deleted["notifications"]
    print(f"Retention enforcement complete: {totals['meter_readings']} meter reading(s), "
          f"{totals['notifications']} notification(s) deleted across {len(org_ids)} organization(s).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the Fase 12 data-retention enforcement job.")
    parser.add_argument("--organization-id", default=None,
                         help="Run for a single organization; omit to run for every organization.")
    args = parser.parse_args()
    asyncio.run(main(args.organization_id))
