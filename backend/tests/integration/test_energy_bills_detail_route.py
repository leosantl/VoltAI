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
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission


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
async def test_get_energy_bill_detail_includes_line_items(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Detail Site {uuid.uuid4()}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": str(uuid.uuid4())},
            cookies={COOKIE_NAME: cookie})).json()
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

        resp = await client.get(f"/energy-bills/{imported['energy_bill_id']}",
                                 cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == imported["energy_bill_id"]
    assert len(body["line_items"]) == 1
    assert body["line_items"][0]["category"] == "energy"


@pytest.mark.asyncio
async def test_get_energy_bill_detail_unknown_id_returns_404(monkeypatch):
    cookie = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/energy-bills/{uuid.uuid4()}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_energy_bill_from_another_org_returns_404(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Detail Iso Site {suffix}",
                                                    "area_m2": 1}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "P", "account_number": str(suffix)},
            cookies={COOKIE_NAME: cookie})).json()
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

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Detail Route Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="bill_role_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        bills_read = (await session.execute(
            select(Permission).where(Permission.code == "bills.read"))).scalar_one()
        session.add(RolePermission(role_id=role_b.id, permission_id=bills_read.id))
        user_b = User(email=f"bill-iso-b-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        session.add(Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role_b.id,
                                status="active"))
        await session.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id_b = await store.create({"user_id": str(user_b.id), "organization_id": str(org_b.id)})
    cookie_b = sign_session_id(session_id_b)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp_b = await client.get(f"/energy-bills/{imported['energy_bill_id']}",
                                   cookies={COOKIE_NAME: cookie_b})
    assert resp_b.status_code == 404
