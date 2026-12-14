import uuid
from datetime import date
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


async def _seed_site_with_audited_bills(org_id: str, suffix, months: list[str]):
    site_id = None
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Dash Site', 1000) "
            "RETURNING id"), {"o": org_id})).scalar()
        await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, meter_type, unit) "
            "VALUES (:o, :s, :sn, 'utility_billing', 'kWh')"),
            {"o": org_id, "s": site_id, "sn": f"MTR-{suffix}"})
        ua_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Prov', :a) RETURNING id"),
            {"o": org_id, "s": site_id, "a": f"ACC-{suffix}"})).scalar()
        ds_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES (:o, 'spreadsheet', 'dash') "
            "RETURNING id"), {"o": org_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_id, "d": ds_id})).scalar()
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
            "RETURNING id"), {"o": org_id})).scalar()
        for month in months:
            await session.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, "
                "ingestion_batch_id, reference_month, issue_date, total_amount, "
                "total_consumption, source_file_id, status) VALUES "
                "(:o, :u, :b, :m, :m, 1000.00, 500.000, :f, 'audited')"),
                {"o": org_id, "u": ua_id, "b": batch_id, "m": date.fromisoformat(month), "f": file_id})
        await session.commit()
    return site_id


@pytest.mark.asyncio
async def test_consumption_dashboard_returns_real_values_for_every_month_with_an_audited_bill(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    site_id = await _seed_site_with_audited_bills(
        org_id, suffix, ["2026-01-01", "2026-02-01", "2026-03-01"])

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            f"/dashboard/consumption?site_id={site_id}&start=2026-01-01&end=2026-03-01",
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_empty"] is False
    assert [p["period"] for p in body["current_period"]] == ["2026-01", "2026-02", "2026-03"]
    assert all(p["has_data"] for p in body["current_period"])
    assert Decimal(body["current_period"][0]["consumption_kwh"]) == Decimal("500")
    assert [p["period"] for p in body["previous_period"]] == ["2025-10", "2025-11", "2025-12"]


@pytest.mark.asyncio
async def test_consumption_dashboard_shows_a_gap_for_a_month_with_no_audited_bill(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    # No bill for 2026-02 — must appear as a gap, never as 0 or an interpolated value.
    site_id = await _seed_site_with_audited_bills(org_id, suffix, ["2026-01-01", "2026-03-01"])

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            f"/dashboard/consumption?site_id={site_id}&start=2026-01-01&end=2026-03-01",
            cookies={COOKIE_NAME: cookie},
        )
    body = resp.json()
    gap = body["current_period"][1]
    assert gap["period"] == "2026-02"
    assert gap["consumption_kwh"] is None
    assert gap["has_data"] is False


@pytest.mark.asyncio
async def test_consumption_dashboard_is_empty_for_a_site_with_no_meters(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    site_id = None
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'No Meter Site', 10) "
            "RETURNING id"), {"o": org_id})).scalar()
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/dashboard/consumption?site_id={site_id}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    body = resp.json()
    assert body == {"site_id": str(site_id), "is_empty": True, "current_period": [], "previous_period": []}


@pytest.mark.asyncio
async def test_consumption_dashboard_returns_404_for_unknown_site(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/dashboard/consumption?site_id={uuid.uuid4()}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
