# backend/tests/integration/test_import_bill_route_enforces_rls.py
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
import app.db as db_module
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


@pytest.mark.asyncio
async def test_import_bill_uses_get_db_for_session_not_plain_get_db(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()

    calls = {"plain": 0}
    original_plain = db_module.get_db

    async def spy_plain(*args, **kwargs):
        calls["plain"] += 1
        async for s in original_plain(*args, **kwargs):
            yield s

    monkeypatch.setattr(db_module, "get_db", spy_plain)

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

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"RLS Bill Site {uuid.uuid4()}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": "A1"},
            cookies={COOKIE_NAME: cookie})).json()
        csv_content = b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,declared_tariff_modality,line_description,line_category,line_quantity,line_unit,line_unit_price,line_amount\n2026-01-01,2026-01-10,,100,10,kWh,convencional,Consumo,energy,10,kWh,10,100\n"
        resp = await client.post(
            "/energy-bills/import", data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")}, cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    assert calls["plain"] == 0, "POST /energy-bills/import must never use the plain (non-RLS) get_db"
