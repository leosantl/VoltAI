import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_meter():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Meter Iso A {suffix}'), ('Meter Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Meter Iso A {suffix}"]
    org_b_id = by_name[f"Meter Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Meter Iso Site', 10) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        meter_id = (await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, meter_type, unit) "
            "VALUES (:o, :s, 'SN-ISO-1', 'submeter', 'kWh') RETURNING id"),
            {"o": org_a_id, "s": site_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM meters WHERE id = :m"), {"m": meter_id})
        assert result.first() is None
