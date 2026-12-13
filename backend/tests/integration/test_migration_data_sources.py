import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_data_sources_table_rejects_unknown_type():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('DS Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO data_sources (organization_id, type, name) VALUES (:o, 'carrier_pigeon', 'x')"),
                {"o": org_id})


@pytest.mark.asyncio
async def test_data_sources_table_accepts_spreadsheet_type():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('DS Migration Org 2 {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        ds_id = (await conn.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES (:o, 'spreadsheet', 'upload') "
            "RETURNING id"), {"o": org_id})).scalar()
        assert ds_id is not None
