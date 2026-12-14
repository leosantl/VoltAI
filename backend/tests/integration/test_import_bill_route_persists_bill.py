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
from app.models.energy_bill import EnergyBill
from app.models.bill_line_item import BillLineItem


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
async def test_import_bill_persists_bill_and_line_items_with_full_confidence_when_tariff_registered(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, org_id = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Bill Site 2 {uuid.uuid4()}",
                                                    "area_m2": 100}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "Prov",
            "account_number": f"ACC-{uuid.uuid4()}"}, cookies={COOKIE_NAME: cookie})).json()
        await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "modality": "convencional",
            "effective_from": "2025-01-01"}, cookies={COOKIE_NAME: cookie})

        csv_content = (
            "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            "line_unit_price,line_amount\n"
            "2026-01-01,2026-01-10,2026-01-25,1500.00,1000.000,kWh,convencional,"
            "Consumo ponta,energy,1000.000,kWh,1.5,1500.00\n"
        ).encode("utf-8")
        resp = await client.post(
            "/energy-bills/import",
            data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "imported"
    assert body["energy_bill_id"] is not None

    async for session in tenant_scoped_session(org_id):
        bill = (await session.execute(
            select(EnergyBill).where(EnergyBill.id == uuid.UUID(body["energy_bill_id"]))
        )).scalar_one()
        line_items = (await session.execute(
            select(BillLineItem).where(BillLineItem.energy_bill_id == bill.id)
        )).scalars().all()
    assert bill.tariff_id is not None
    assert bill.status == "imported"
    assert all(c >= 0.8 for c in bill.field_confidence.values())
    assert len(line_items) == 1


@pytest.mark.asyncio
async def test_import_bill_is_under_review_when_no_effective_tariff_is_registered(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, org_id = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Bill Site 3 {uuid.uuid4()}",
                                                    "area_m2": 100}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "Prov",
            "account_number": f"ACC-{uuid.uuid4()}"}, cookies={COOKIE_NAME: cookie})).json()
        # No tariff registered for this utility_account at all.

        csv_content = (
            "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            "line_unit_price,line_amount\n"
            "2026-01-01,2026-01-10,,1500.00,1000.000,kWh,convencional,"
            "Consumo ponta,energy,1000.000,kWh,1.5,1500.00\n"
        ).encode("utf-8")
        resp = await client.post(
            "/energy-bills/import",
            data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    body = resp.json()
    assert body["status"] == "under_review"

    async for session in tenant_scoped_session(org_id):
        bill = (await session.execute(
            select(EnergyBill).where(EnergyBill.id == uuid.UUID(body["energy_bill_id"]))
        )).scalar_one()
    assert bill.tariff_id is None
    assert bill.field_confidence["tariff_id"] == 0.0
