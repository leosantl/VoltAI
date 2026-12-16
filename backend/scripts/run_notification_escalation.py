"""Mirrors scripts/run_action_plan_overdue_check.py/scripts/run_savings_verification_check.py
exactly -- this codebase has no shared "every organization" helper (each job script inlines its
own `select(Organization)` query), so this file follows that same, already-established pattern
rather than inventing a new cross-script module."""
import argparse
import asyncio
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.jobs.notification_escalation import escalate_stale_critical_notifications_for_organization
from app.models.organization import Organization


async def main(organization_id: str | None) -> None:
    if organization_id is not None:
        org_ids = [organization_id]
    else:
        async with AsyncSessionLocal() as session:
            org_ids = [str(o.id) for o in (await session.execute(select(Organization))).scalars().all()]

    total = 0
    for org_id in org_ids:
        total += await escalate_stale_critical_notifications_for_organization(org_id)
    print(f"Escalation check complete: {total} notification(s) escalated across "
          f"{len(org_ids)} organization(s).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the M9-2 notification escalation check.")
    parser.add_argument("--organization-id", default=None,
                         help="Run for a single organization; omit to run for every organization.")
    args = parser.parse_args()
    asyncio.run(main(args.organization_id))
