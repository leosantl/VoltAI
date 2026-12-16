import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_meters_integration_id_rejects_an_unknown_integration():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Meter FK Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        site_id = (await conn.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'FK Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO meters (organization_id, site_id, serial_number, integration_id) "
                "VALUES (:o, :s, 'SN-FK-TEST', :i)"),
                {"o": org_id, "s": site_id, "i": str(uuid.uuid4())})


@pytest.mark.asyncio
async def test_meters_integration_id_accepts_a_real_integration():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Meter FK Org Ok {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        site_id = (await conn.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'FK Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        integration_id = (await conn.execute(text(
            "INSERT INTO integrations (organization_id, type, name) "
            "VALUES (:o, 'modbus_tcp', 'FK Gateway') RETURNING id"), {"o": org_id})).scalar()
        row = (await conn.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, integration_id) "
            "VALUES (:o, :s, 'SN-FK-OK', :i) RETURNING integration_id"),
            {"o": org_id, "s": site_id, "i": integration_id})).one()
        assert str(row.integration_id) == str(integration_id)
