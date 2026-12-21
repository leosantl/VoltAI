"""CI/E2E-ONLY (ADR-0030). NEVER used in production, never referenced by docs/deployment.md's
production runbook. scripts/run_integration_polling.py's own default connector factory
deliberately raises NotImplementedError for any active integration (ADR-0020 -- no real Modbus/
MQTT hardware or vault-resolved credential exists in this environment). This script drives the
exact same production function, poll_integrations_for_organization, with a fake connector that
returns zero readings -- so the Playwright E2E suite can exercise 100% real heartbeat/notification
logic, faking only the one piece of infrastructure ADR-0020 never built."""
import argparse
import asyncio
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.integrations.base import ConnectorHealth
from app.jobs.integration_polling import poll_integrations_for_organization
from app.models.organization import Organization


class _NoReadingsFakeConnector:
    async def fetch_readings(self):
        return []

    async def health_check(self):
        return ConnectorHealth(status="healthy")


def _fake_connector_factory(integration):
    return _NoReadingsFakeConnector()


async def main(organization_id: str | None) -> None:
    if organization_id is None:
        async with AsyncSessionLocal() as session:
            org = (await session.execute(
                select(Organization).where(Organization.name == "VoltAI E2E Org"))).scalar_one()
            organization_id = str(org.id)
    result = await poll_integrations_for_organization(organization_id, _fake_connector_factory)
    print(f"[E2E-only] Integration polling complete: {result}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="CI/E2E-only: run integration polling with a fake connector. Never use in production.")
    parser.add_argument("--organization-id", default=None,
                         help="Defaults to the dedicated 'VoltAI E2E Org'.")
    args = parser.parse_args()
    asyncio.run(main(args.organization_id))
