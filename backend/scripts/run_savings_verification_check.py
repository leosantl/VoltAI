import argparse
import asyncio
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.jobs.savings_verification import verify_eligible_savings_measurements_for_organization
from app.models.organization import Organization


async def main(organization_id: str | None) -> None:
    if organization_id is not None:
        org_ids = [organization_id]
    else:
        async with AsyncSessionLocal() as session:
            org_ids = [str(o.id) for o in (await session.execute(select(Organization))).scalars().all()]

    total = 0
    for org_id in org_ids:
        total += await verify_eligible_savings_measurements_for_organization(org_id)
    print(f"Verification check complete: {total} savings measurement(s) verified across "
          f"{len(org_ids)} organization(s).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the M6-3 savings verification check.")
    parser.add_argument("--organization-id", default=None,
                         help="Run for a single organization; omit to run for every organization.")
    args = parser.parse_args()
    asyncio.run(main(args.organization_id))
