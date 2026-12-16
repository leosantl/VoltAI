import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.integrations.base import Connector, ConnectorError
from app.integrations.modbus_tcp import ModbusTCPConnector
from app.integrations.mqtt import MQTTConnector
from app.models.integration import Integration

router = APIRouter(tags=["integrations"])

SUPPORTED_INTEGRATION_TYPES = ("modbus_tcp", "mqtt")  # ADR-0020's own V1 scope boundary


def _integration_to_dict(i: Integration) -> dict:
    return {
        "id": str(i.id), "organization_id": str(i.organization_id), "type": i.type,
        "name": i.name, "config": i.config, "credential_ref": i.credential_ref,
        "status": i.status,
        "last_heartbeat_at": i.last_heartbeat_at.isoformat() if i.last_heartbeat_at else None,
        "health_status": i.health_status,
    }


class CreateIntegrationRequest(BaseModel):
    type: str
    name: str
    config: dict = {}
    credential_ref: str | None = None


@router.post("/integrations", status_code=status.HTTP_201_CREATED)
async def create_integration(
    payload: CreateIntegrationRequest,
    session: dict = Depends(require_permission("integrations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    if payload.type not in SUPPORTED_INTEGRATION_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"unsupported integration type: {payload.type!r} (V1 only supports "
                   f"{SUPPORTED_INTEGRATION_TYPES!r} -- ADR-0020)")
    organization_id = uuid.UUID(session["organization_id"])
    integration = Integration(
        organization_id=organization_id, type=payload.type, name=payload.name,
        config=payload.config, credential_ref=payload.credential_ref,
        status="inactive", health_status="down",
    )
    db.add(integration)
    await db.commit()
    return _integration_to_dict(integration)


@router.get("/integrations")
async def list_integrations(
    session: dict = Depends(require_permission("integrations.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    rows = (await db.execute(
        select(Integration).where(Integration.organization_id == organization_id)
    )).scalars().all()
    if not rows:
        return {"is_empty": True, "integrations": []}
    return {"is_empty": False, "integrations": [_integration_to_dict(i) for i in rows]}


async def _get_org_integration_or_404(
    db: AsyncSession, integration_id: uuid.UUID, organization_id: uuid.UUID,
) -> Integration:
    integration = (await db.execute(
        select(Integration).where(Integration.id == integration_id,
                                   Integration.organization_id == organization_id)
    )).scalar_one_or_none()
    if integration is None:
        raise HTTPException(status_code=404, detail="integration not found")
    return integration


@router.get("/integrations/{integration_id}")
async def get_integration(
    integration_id: uuid.UUID,
    session: dict = Depends(require_permission("integrations.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    integration = await _get_org_integration_or_404(db, integration_id, organization_id)
    return _integration_to_dict(integration)


def _build_connector_from_type(integration: Integration, client) -> Connector:
    """Local equivalent of app/jobs/integration_polling.py::build_connector (that module's own
    Tasks 14-16 are being developed in parallel by another agent at the time this route module
    was written; importing from an in-flight module would create an unreviewed cross-module
    dependency, so this route module deliberately keeps its own small copy here instead. The
    orchestrator should consolidate the two into one shared factory once both land -- this is a
    known, documented duplication, not an oversight)."""
    if integration.type == "modbus_tcp":
        return ModbusTCPConnector(client, integration.config.get("registers", []))
    if integration.type == "mqtt":
        return MQTTConnector(client, integration.config.get("topic_map", {}))
    raise ValueError(f"unsupported integration type: {integration.type!r}")


def _unwired_client_factory(integration: Integration):
    """Same documented gap as scripts/run_integration_polling.py's own _unwired_client_factory
    (Assumption 9): this environment has no real Modbus/MQTT hardware or broker access, and
    credential_ref is not resolved to a real secret (ADR-0020). Every test in this plan
    monkeypatches `connector_factory` below directly, so this function is never actually invoked
    by a test -- only by a real, as-yet-unbuilt transport wiring."""
    raise NotImplementedError(
        f"no real transport wired for integration type {integration.type!r} yet -- see "
        f"ADR-0020/Assumption 9.")


def connector_factory(integration: Integration) -> Connector:
    """Looked up by *name*, at call time, inside test_integration_connection/activate_integration
    below -- never bound at route-decoration time, so monkeypatch.setattr(routes_integrations,
    'connector_factory', fake) genuinely redirects every call, unlike Depends()."""
    return _build_connector_from_type(integration, _unwired_client_factory(integration))


@router.post("/integrations/{integration_id}/test-connection")
async def test_integration_connection(
    integration_id: uuid.UUID,
    session: dict = Depends(require_permission("integrations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    integration = await _get_org_integration_or_404(db, integration_id, organization_id)
    connector = connector_factory(integration)
    try:
        health = await connector.health_check()
    except ConnectorError as err:
        return {"status": "down", "error_code": err.code, "message": err.message}
    return {"status": health.status, "error_code": health.error_code, "message": health.message}


@router.patch("/integrations/{integration_id}/activate")
async def activate_integration(
    integration_id: uuid.UUID,
    session: dict = Depends(require_permission("integrations.manage")),
    db: AsyncSession = Depends(get_db_for_session),
):
    """M8-2's own acceptance criterion ('teste de conexão antes de ativar') is enforced by
    calling health_check() right now, every time -- never by trusting a separately-cached result
    from a prior POST .../test-connection call, so a config edited between the two calls can
    never be activated on stale evidence."""
    organization_id = uuid.UUID(session["organization_id"])
    integration = await _get_org_integration_or_404(db, integration_id, organization_id)
    connector = connector_factory(integration)
    try:
        health = await connector.health_check()
    except ConnectorError as err:
        integration.status = "error"
        await db.commit()
        raise HTTPException(
            status_code=409,
            detail=f"connection test failed ({err.code}): {err.message}")
    if health.status != "healthy":
        integration.status = "error"
        await db.commit()
        raise HTTPException(
            status_code=409,
            detail=f"connection test failed ({health.error_code}): {health.message}")
    integration.status = "active"
    await db.commit()
    return _integration_to_dict(integration)
