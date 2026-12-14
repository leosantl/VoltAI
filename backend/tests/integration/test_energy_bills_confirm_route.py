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
    return sign_session_id(session_id), str(admin.id)


@pytest.mark.asyncio
async def test_confirm_energy_bill_succeeds_when_all_fields_meet_threshold(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, admin_id = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Confirm Site {uuid.uuid4()}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": str(uuid.uuid4())},
            cookies={COOKIE_NAME: cookie})).json()
        await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "modality": "convencional",
            "effective_from": "2025-01-01"}, cookies={COOKIE_NAME: cookie})

        csv_content = (
            b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            b"declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            b"line_unit_price,line_amount\n"
            b"2026-01-01,2026-01-10,,100,10,kWh,convencional,Consumo,energy,10,kWh,10,100\n"
        )
        imported = (await client.post(
            "/energy-bills/import", data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")}, cookies={COOKIE_NAME: cookie},
        )).json()
        assert imported["status"] == "imported"
        bill_id = imported["energy_bill_id"]

        resp = await client.post(f"/energy-bills/{bill_id}/confirm", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "audited"
    assert body["confirmed_by_user_id"] == admin_id
    assert body["confirmed_at"] is not None


@pytest.mark.asyncio
async def test_confirm_energy_bill_rejects_low_confidence_fields(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, _ = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Confirm Site 2 {uuid.uuid4()}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": str(uuid.uuid4())},
            cookies={COOKIE_NAME: cookie})).json()
        # No tariff registered: tariff_id confidence will be 0.0 -> blocks confirm.
        csv_content = (
            b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            b"declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            b"line_unit_price,line_amount\n"
            b"2026-01-01,2026-01-10,,100,10,kWh,convencional,Consumo,energy,10,kWh,10,100\n"
        )
        imported = (await client.post(
            "/energy-bills/import", data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")}, cookies={COOKIE_NAME: cookie},
        )).json()
        assert imported["status"] == "under_review"
        bill_id = imported["energy_bill_id"]

        resp = await client.post(f"/energy-bills/{bill_id}/confirm", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
    assert "tariff_id" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_confirm_energy_bill_succeeds_after_manual_tariff_correction(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, _ = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Confirm Site 3 {uuid.uuid4()}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": str(uuid.uuid4())},
            cookies={COOKIE_NAME: cookie})).json()
        # No tariff registered yet at import time -> zero effective tariffs match -> tariff_id
        # confidence 0.0 (same starting state as Task 33's test).
        csv_content = (
            b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            b"declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            b"line_unit_price,line_amount\n"
            b"2026-01-01,2026-01-10,,100,10,kWh,convencional,Consumo,energy,10,kWh,10,100\n"
        )
        imported = (await client.post(
            "/energy-bills/import", data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")}, cookies={COOKIE_NAME: cookie},
        )).json()
        assert imported["status"] == "under_review"
        bill_id = imported["energy_bill_id"]

        # Auditor registers the missing tariff after the fact, then manually attaches it to the
        # bill via PATCH -- a human-provided value is fully trusted (Task 31), raising
        # tariff_id's confidence to 1.0 regardless of what auto-resolution found at import time.
        tariff = (await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "modality": "convencional",
            "effective_from": "2025-01-01"}, cookies={COOKIE_NAME: cookie})).json()
        await client.patch(f"/energy-bills/{bill_id}", json={"tariff_id": tariff["id"]},
                            cookies={COOKIE_NAME: cookie})
        resp = await client.post(f"/energy-bills/{bill_id}/confirm", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["status"] == "audited"


from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission


@pytest.mark.asyncio
async def test_confirm_energy_bill_requires_bills_audit_not_just_bills_write(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, _ = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"RBAC Confirm Site {suffix}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": str(suffix)},
            cookies={COOKIE_NAME: cookie})).json()
        await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "modality": "convencional",
            "effective_from": "2025-01-01"}, cookies={COOKIE_NAME: cookie})
        csv_content = (
            b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            b"declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            b"line_unit_price,line_amount\n"
            b"2026-01-01,2026-01-10,,100,10,kWh,convencional,Consumo,energy,10,kWh,10,100\n"
        )
        imported = (await client.post(
            "/energy-bills/import", data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")}, cookies={COOKIE_NAME: cookie},
        )).json()
        bill_id = imported["energy_bill_id"]

    async with AsyncSessionLocal() as session:
        org = (await session.execute(select(Membership))).scalars().first()
        role_write_only = Role(organization_id=org.organization_id,
                                name=f"write_only_{suffix}", is_system_role=False)
        session.add(role_write_only)
        await session.flush()
        bills_write = (await session.execute(
            select(Permission).where(Permission.code == "bills.write"))).scalar_one()
        session.add(RolePermission(role_id=role_write_only.id, permission_id=bills_write.id))
        user_write_only = User(email=f"write-only-{suffix}@test.local")
        session.add(user_write_only)
        await session.flush()
        session.add(Membership(organization_id=org.organization_id, user_id=user_write_only.id,
                                role_id=role_write_only.id, status="active"))
        await session.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id_write_only = await store.create(
        {"user_id": str(user_write_only.id), "organization_id": str(org.organization_id)})
    cookie_write_only = sign_session_id(session_id_write_only)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/energy-bills/{bill_id}/confirm",
                                  cookies={COOKIE_NAME: cookie_write_only})
    assert resp.status_code == 403
