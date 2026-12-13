import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_file():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Files Iso A {suffix}'), ('Files Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Files Iso A {suffix}"]
    org_b_id = by_name[f"Files Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'other') "
            "RETURNING id"), {"o": org_a_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM files WHERE id = :f"), {"f": file_id})
        assert result.first() is None
