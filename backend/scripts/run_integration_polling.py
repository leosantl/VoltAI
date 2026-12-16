"""Mirrors scripts/run_savings_verification_check.py exactly. `_unwired_client_factory` is a
deliberate, documented gap (Assumption 9): this execution environment has no real Modbus/MQTT
hardware or broker access, and resolving `credential_ref` to a real secret requires a vault
product this phase does not pick (ADR-0020). Running this script against an organization with at
least one `active` integration today raises NotImplementedError with a clear message, rather than
silently pretending to have polled real hardware; against zero active integrations (the default,
invoice/spreadsheet-only path, M8-4) it prints a normal zero-activity summary and never reaches
that code path at all."""
import argparse
import asyncio
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.jobs.integration_polling import build_connector, poll_integrations_for_organization
from app.models.organization import Organization


def _unwired_client_factory(integration):
    raise NotImplementedError(
        f"no real transport wired for integration type {integration.type!r} yet -- this "
        f"environment's scope is the connector interface and job orchestration (M8-1/M8-3), not "
        f"a live Modbus/MQTT credential flow. Inject a real client factory, and resolve "
        f"credential_ref to an actual secret, once that access is available (see ADR-0020).")


def _connector_factory(integration):
    return build_connector(integration, _unwired_client_factory(integration))


async def main(organization_id: str | None) -> None:
    if organization_id is not None:
        org_ids = [organization_id]
    else:
        async with AsyncSessionLocal() as session:
            org_ids = [str(o.id) for o in (await session.execute(select(Organization))).scalars().all()]

    totals = {"polled": 0, "readings_written": 0, "notifications_created": 0}
    for org_id in org_ids:
        result = await poll_integrations_for_organization(org_id, _connector_factory)
        for key in totals:
            totals[key] += result[key]
    print(f"Integration polling complete: {totals['polled']} integration(s) polled, "
          f"{totals['readings_written']} reading(s) written, "
          f"{totals['notifications_created']} integration_down notification(s) created across "
          f"{len(org_ids)} organization(s).")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the M8-3 integration polling/heartbeat check.")
    parser.add_argument("--organization-id", default=None,
                         help="Run for a single organization; omit to run for every organization.")
    args = parser.parse_args()
    asyncio.run(main(args.organization_id))
