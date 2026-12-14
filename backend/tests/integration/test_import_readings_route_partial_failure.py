import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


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
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_import_readings_marks_batch_partially_failed_with_mixed_rows(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Partial Site {suffix}", "area_m2": 1},
                                   cookies={COOKIE_NAME: cookie})).json()
        meter = (await client.post(
            "/meters", json={"site_id": site["id"], "serial_number": f"SN-{suffix}"},
            cookies={COOKIE_NAME: cookie})).json()

        csv_content = (
            "meter_serial_number,ts,value,unit,reading_type\n"
            f"SN-{suffix},2026-01-01T00:00:00,100,kWh,interval\n"
            "SN-DOES-NOT-EXIST,2026-01-01T01:00:00,50,kWh,interval\n"
        ).encode("utf-8")
        resp = await client.post(
            "/meters/import-readings",
            files={"file": ("readings.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    body = resp.json()
    assert body["status"] == "partially_failed"
    assert body["row_count"] == 1
    assert body["error_count"] == 1


@pytest.mark.asyncio
async def test_import_readings_marks_batch_failed_when_every_row_errors(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie = await _admin_cookie(monkeypatch)

    csv_content = (
        "meter_serial_number,ts,value,unit,reading_type\n"
        "SN-DOES-NOT-EXIST,2026-01-01T01:00:00,50,kWh,interval\n"
    ).encode("utf-8")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/meters/import-readings",
            files={"file": ("readings.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    body = resp.json()
    assert body["status"] == "failed"
    assert body["row_count"] == 0
    assert body["error_count"] == 1
