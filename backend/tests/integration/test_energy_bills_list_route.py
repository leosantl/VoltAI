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


async def _import_bill(client, cookie, csv_content):
    site = (await client.post("/sites", json={"name": f"List Site {uuid.uuid4()}", "area_m2": 1},
                               cookies={COOKIE_NAME: cookie})).json()
    ua = (await client.post("/utility-accounts", json={
        "site_id": site["id"], "utility_provider_name": "P", "account_number": str(uuid.uuid4())},
        cookies={COOKIE_NAME: cookie})).json()
    resp = await client.post(
        "/energy-bills/import", data={"utility_account_id": ua["id"]},
        files={"file": ("bill.csv", csv_content, "text/csv")}, cookies={COOKIE_NAME: cookie},
    )
    return resp.json()


@pytest.mark.asyncio
async def test_list_energy_bills_filters_by_status(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie = await _admin_cookie(monkeypatch)

    full_confidence_csv = (
        b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
        b"declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
        b"line_unit_price,line_amount\n"
        b"2026-01-01,2026-01-10,,100,10,kWh,convencional,Consumo,energy,10,kWh,10,100\n"
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        body = await _import_bill(client, cookie, full_confidence_csv)
        assert body["status"] == "under_review"  # no tariff registered -> tariff_id confidence 0.0

        resp_under_review = await client.get("/energy-bills?status=under_review",
                                              cookies={COOKIE_NAME: cookie})
        resp_audited = await client.get("/energy-bills?status=audited", cookies={COOKIE_NAME: cookie})
    assert any(b["id"] == body["energy_bill_id"] for b in resp_under_review.json())
    assert not any(b["id"] == body["energy_bill_id"] for b in resp_audited.json())
