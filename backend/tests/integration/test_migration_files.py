import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_files_table_rejects_unknown_purpose():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Files Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
                "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'nonsense')"),
                {"o": org_id})


@pytest.mark.asyncio
async def test_files_table_accepts_reading_source_purpose():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Files Migration Org 2 {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        file_id = (await conn.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'reading_source') "
            "RETURNING id"), {"o": org_id})).scalar()
        assert file_id is not None
