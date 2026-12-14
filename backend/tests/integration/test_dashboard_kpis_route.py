import uuid
from decimal import Decimal
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select, text
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, tenant_scoped_session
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
    return sign_session_id(session_id), str(membership.organization_id)


async def _seed_kpi_site(org_id: str, suffix, area_m2: str, occupancy_profile_sql: str, with_bill: bool):
    site_id = None
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            f"INSERT INTO sites (organization_id, name, area_m2, occupancy_profile) "
            f"VALUES (:o, 'KPI Site', {area_m2}, {occupancy_profile_sql}) RETURNING id"),
            {"o": org_id})).scalar()
        await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, meter_type, unit) "
            "VALUES (:o, :s, :sn, 'utility_billing', 'kWh')"),
            {"o": org_id, "s": site_id, "sn": f"MTR-{suffix}"})
        if with_bill:
            ua_id = (await session.execute(text(
                "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
                "account_number) VALUES (:o, :s, 'Prov', :a) RETURNING id"),
                {"o": org_id, "s": site_id, "a": f"ACC-{suffix}"})).scalar()
            ds_id = (await session.execute(text(
                "INSERT INTO data_sources (organization_id, type, name) VALUES "
                "(:o, 'spreadsheet', 'kpi') RETURNING id"), {"o": org_id})).scalar()
            batch_id = (await session.execute(text(
                "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
                "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_id, "d": ds_id})).scalar()
            file_id = (await session.execute(text(
                "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
                "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
                "RETURNING id"), {"o": org_id})).scalar()
            await session.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, "
                "ingestion_batch_id, reference_month, issue_date, total_amount, "
                "total_consumption, source_file_id, status) VALUES "
                "(:o, :u, :b, '2026-01-01', '2026-01-10', 1500.00, 1000.000, :f, 'audited')"),
                {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id})
        await session.commit()
    return site_id


@pytest.mark.asyncio
async def test_kpis_route_computes_all_three_m1_5_indicators(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    site_id = await _seed_kpi_site(
        org_id, suffix, area_m2="200.00", occupancy_profile_sql="'{\"occupant_count\": 40}'::jsonb",
        with_bill=True,
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            f"/dashboard/kpis?site_id={site_id}&start=2026-01-01&end=2026-01-01",
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_empty"] is False
    assert Decimal(body["total_consumption_kwh"]) == Decimal("1000")
    assert Decimal(body["total_cost_amount"]) == Decimal("1500.00")
    assert Decimal(body["kwh_per_m2"]) == Decimal("5.00")
    assert Decimal(body["kwh_per_occupant"]) == Decimal("25.00")
    assert Decimal(body["cost_per_kwh"]) == Decimal("1.5000")


@pytest.mark.asyncio
async def test_kpis_route_is_empty_when_the_site_has_a_meter_but_no_audited_bill(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    site_id = await _seed_kpi_site(org_id, suffix, area_m2="100.00", occupancy_profile_sql="NULL",
                                    with_bill=False)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/dashboard/kpis?site_id={site_id}", cookies={COOKIE_NAME: cookie})
    body = resp.json()
    assert body["is_empty"] is True
    assert body["total_consumption_kwh"] is None
    assert body["kwh_per_m2"] is None


@pytest.mark.asyncio
async def test_kpis_route_kwh_per_occupant_is_null_without_an_occupancy_profile(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    site_id = await _seed_kpi_site(org_id, suffix, area_m2="100.00", occupancy_profile_sql="NULL",
                                    with_bill=True)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            f"/dashboard/kpis?site_id={site_id}&start=2026-01-01&end=2026-01-01",
            cookies={COOKIE_NAME: cookie},
        )
    body = resp.json()
    assert body["is_empty"] is False
    assert body["kwh_per_occupant"] is None
    assert body["kwh_per_m2"] is not None  # area_m2 is always known, unlike occupancy
