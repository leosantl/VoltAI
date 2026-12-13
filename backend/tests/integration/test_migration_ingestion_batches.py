import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_ingestion_batches_requires_data_source_id():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('IB Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO ingestion_batches (organization_id, status) VALUES (:o, 'pending')"),
                {"o": org_id})


@pytest.mark.asyncio
async def test_ingestion_batches_rejects_unknown_status():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('IB Migration Org 2 {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        ds_id = (await conn.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES (:o, 'spreadsheet', 'x') "
            "RETURNING id"), {"o": org_id})).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
                "VALUES (:o, :d, 'exploding')"), {"o": org_id, "d": ds_id})
