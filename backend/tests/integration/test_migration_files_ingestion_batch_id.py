import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_files_table_has_nullable_ingestion_batch_id_fk():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Files IB Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        ds_id = (await conn.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES (:o, 'spreadsheet', 'x') "
            "RETURNING id"), {"o": org_id})).scalar()
        batch_id = (await conn.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_id, "d": ds_id})).scalar()
        file_id = (await conn.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose, ingestion_batch_id) VALUES "
            "(:o, 'k', 'f.csv', 'text/csv', 10, 'reading_source', :b) RETURNING id"),
            {"o": org_id, "b": batch_id})).scalar()
        assert file_id is not None

        file_without_batch_id = (await conn.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k2', 'f2.csv', 'text/csv', 10, 'other') "
            "RETURNING id"), {"o": org_id})).scalar()
        assert file_without_batch_id is not None
