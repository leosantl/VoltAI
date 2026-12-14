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
from app.models.meter_reading import MeterReading
from app.models.ingestion_batch import IngestionBatch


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
async def test_import_readings_persists_meter_readings_with_provenance(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Import Site {suffix}", "area_m2": 1},
                                   cookies={COOKIE_NAME: cookie})).json()
        meter = (await client.post(
            "/meters", json={"site_id": site["id"], "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie})).json()

        csv_content = (
            "meter_serial_number,ts,value,unit,reading_type\n"
            f"SN-{suffix},2026-01-01T00:00:00,100.5,kWh,interval\n"
        ).encode("utf-8")
        resp = await client.post(
            "/meters/import-readings",
            files={"file": ("readings.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    body = resp.json()
    assert body["row_count"] == 1
    assert body["error_count"] == 0
    assert body["status"] == "succeeded"

    async for session in tenant_scoped_session(org_id):
        batch = (await session.execute(
            select(IngestionBatch).where(IngestionBatch.id == uuid.UUID(body["id"]))
        )).scalar_one()
        readings = (await session.execute(
            select(MeterReading).where(MeterReading.meter_id == uuid.UUID(meter["id"]))
        )).scalars().all()
    assert len(readings) == 1
    assert readings[0].ingestion_batch_id == batch.id
    assert readings[0].data_source_id == batch.data_source_id
    assert str(readings[0].value) == "100.500"
