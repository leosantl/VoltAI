import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_meters_table_rejects_missing_site_id():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Meter Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO meters (organization_id, serial_number, meter_type, unit) "
                "VALUES (:o, 'SN-1', 'submeter', 'kWh')"), {"o": org_id})


@pytest.mark.asyncio
async def test_meters_table_rejects_unknown_meter_type_and_unit():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Meter Migration Org 2 {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        site_id = (await conn.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Meter Site', 10) "
            "RETURNING id"), {"o": org_id})).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO meters (organization_id, site_id, serial_number, meter_type, unit) "
                "VALUES (:o, :s, 'SN-2', 'laser', 'kWh')"), {"o": org_id, "s": site_id})
