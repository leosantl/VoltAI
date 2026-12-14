# backend/tests/integration/test_import_readings_route_enforces_rls.py
import pytest
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select, text
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, get_db_for_session, tenant_scoped_session
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


@pytest.mark.asyncio
async def test_import_readings_route_is_wired_through_the_rls_enforced_voltai_app_session(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()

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
    cookie = sign_session_id(session_id)

    observed_current_user = []

    async def spying_get_db_for_session(session: dict = Depends(dependencies.get_current_session)):
        async for db in tenant_scoped_session(session.get("organization_id")):
            row = await db.execute(text("SELECT current_user"))
            observed_current_user.append(row.scalar())
            yield db

    app.dependency_overrides[get_db_for_session] = spying_get_db_for_session
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.post(
                "/meters/import-readings",
                files={"file": ("readings.csv", b"meter_serial_number,ts,value,unit,reading_type\n",
                                 "text/csv")},
                cookies={COOKIE_NAME: cookie},
            )
    finally:
        app.dependency_overrides.pop(get_db_for_session, None)

    assert resp.status_code == 201
    assert observed_current_user
    assert all(user == "voltai_app" for user in observed_current_user)
