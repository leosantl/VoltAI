import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership
from app.models.file import File
from app.models.data_source import DataSource
from app.models.ingestion_batch import IngestionBatch
from app.storage import get_file_storage


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id), str(membership.organization_id)


@pytest.mark.asyncio
async def test_import_readings_creates_data_source_file_and_batch(monkeypatch, tmp_path):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    monkeypatch.setattr(dependencies, "get_redis", lambda: FakeRedis())
    cookie, org_id = await _admin_cookie(monkeypatch)
    csv_content = b"meter_serial_number,ts,value,unit,reading_type\n"

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/meters/import-readings",
            files={"file": ("readings.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    body = resp.json()

    async for session in tenant_scoped_session(org_id):
        batch = (await session.execute(
            select(IngestionBatch).where(IngestionBatch.id == uuid.UUID(body["id"]))
        )).scalar_one()
        data_source = (await session.execute(
            select(DataSource).where(DataSource.id == batch.data_source_id)
        )).scalar_one()
        file_row = (await session.execute(
            select(File).where(File.ingestion_batch_id == batch.id)
        )).scalar_one()
    assert data_source.type == "spreadsheet"
    assert file_row.original_filename == "readings.csv"
    assert file_row.purpose == "reading_source"
