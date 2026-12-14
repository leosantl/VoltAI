import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_ingestion_batch():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('IB Iso A {suffix}'), ('IB Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"IB Iso A {suffix}"]
    org_b_id = by_name[f"IB Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        ds_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES (:o, 'spreadsheet', 'x') "
            "RETURNING id"), {"o": org_a_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"),
            {"o": org_a_id, "d": ds_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(
            text("SELECT id FROM ingestion_batches WHERE id = :b"), {"b": batch_id})
        assert result.first() is None
