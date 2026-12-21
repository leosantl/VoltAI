"""CI/E2E-ONLY (ADR-0030). NEVER used in production, never referenced by docs/deployment.md's
production runbook. scripts/run_integration_polling.py's own default connector factory
deliberately raises NotImplementedError for any active integration (ADR-0020 -- no real Modbus/
MQTT hardware or vault-resolved credential exists in this environment). This script drives the
exact same production function, poll_integrations_for_organization, with a fake connector that
returns zero readings -- so the Playwright E2E suite can exercise 100% real heartbeat/notification
logic, faking only the one piece of infrastructure ADR-0020 never built.

Follow-up (verified against the real app while building the Playwright suite -- see
frontend/e2e/README.md): `PATCH /integrations/{id}/activate` calls `connector_factory(integration)`
directly (never injectable via FastAPI Depends()), and the production `connector_factory` in
app/api/routes_integrations.py unconditionally raises NotImplementedError (the exact same
ADR-0020 gap, just reached from the HTTP route instead of the polling job). Every backend test of
that route (tests/integration/test_integrations_route_activate.py) only ever exercises it by
monkeypatching `routes_integrations.connector_factory` at the Python-process level -- something a
Playwright spec, running against a real separate server process, structurally cannot do. So a
freshly-created integration can never really reach status='active' by clicking "Ativar" in this
environment (clicking it 500s). `_activate_inactive_e2e_integrations` below flips status to
'active' directly in the database for the E2E org only, immediately before polling -- it never
calls the connector factory and never pretends a connection test passed; it exists solely so
`poll_integrations_for_organization`'s own, 100%-real, is_integration_stale/notify logic (the
actual subject of the E2E "notificação" journey) has an eligible row to find."""
import argparse
import asyncio
from sqlalchemy import select, update
from app.db import AsyncSessionLocal
from app.integrations.base import ConnectorHealth
from app.jobs.integration_polling import poll_integrations_for_organization
from app.models.integration import Integration
from app.models.organization import Organization


class _NoReadingsFakeConnector:
    async def fetch_readings(self):
        return []

    async def health_check(self):
        return ConnectorHealth(status="healthy")


def _fake_connector_factory(integration):
    return _NoReadingsFakeConnector()


async def _activate_inactive_e2e_integrations(organization_id: str) -> None:
    """CI/E2E-only (see module docstring): bypasses the broken `/activate` route entirely --
    never calls connector_factory -- so the real heartbeat/notification logic below has an
    'active' integration to poll."""
    async with AsyncSessionLocal() as session:
        await session.execute(
            update(Integration)
            .where(Integration.organization_id == organization_id, Integration.status == "inactive")
            .values(status="active")
        )
        await session.commit()


async def main(organization_id: str | None) -> None:
    if organization_id is None:
        async with AsyncSessionLocal() as session:
            org = (await session.execute(
                select(Organization).where(Organization.name == "VoltAI E2E Org"))).scalar_one()
            organization_id = str(org.id)
    await _activate_inactive_e2e_integrations(organization_id)
    result = await poll_integrations_for_organization(organization_id, _fake_connector_factory)
    print(f"[E2E-only] Integration polling complete: {result}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="CI/E2E-only: run integration polling with a fake connector. Never use in production.")
    parser.add_argument("--organization-id", default=None,
                         help="Defaults to the dedicated 'VoltAI E2E Org'.")
    args = parser.parse_args()
    asyncio.run(main(args.organization_id))
