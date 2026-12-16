import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org(conn) -> str:
    return (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Integration Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()


@pytest.mark.asyncio
async def test_integrations_table_rejects_an_unsupported_type():
    async with engine.begin() as conn:
        org_id = await _org(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO integrations (organization_id, type, name) "
                "VALUES (:o, 'bacnet', 'Gateway BACnet')"), {"o": org_id})


@pytest.mark.asyncio
async def test_integrations_table_rejects_an_unknown_status():
    async with engine.begin() as conn:
        org_id = await _org(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO integrations (organization_id, type, name, status) "
                "VALUES (:o, 'modbus_tcp', 'Gateway Modbus', 'bogus')"), {"o": org_id})


@pytest.mark.asyncio
async def test_integrations_table_accepts_a_valid_row_with_defaults():
    async with engine.begin() as conn:
        org_id = await _org(conn)
        row = (await conn.execute(text(
            "INSERT INTO integrations (organization_id, type, name) "
            "VALUES (:o, 'mqtt', 'Broker da subestação') "
            "RETURNING id, status, health_status, config, credential_ref"),
            {"o": org_id})).one()
        assert row.status == "inactive"
        assert row.health_status == "down"
        assert row.config == {}
        assert row.credential_ref is None
