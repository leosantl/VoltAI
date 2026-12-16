import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_integration():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Integration Iso A {suffix}'), ('Integration Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Integration Iso A {suffix}"]
    org_b_id = by_name[f"Integration Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        integration_id = (await session.execute(text(
            "INSERT INTO integrations (organization_id, type, name) "
            "VALUES (:o, 'modbus_tcp', 'Iso Gateway') RETURNING id"),
            {"o": org_a_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM integrations WHERE id = :i"),
                                         {"i": integration_id})
        assert result.first() is None
