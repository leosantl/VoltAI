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


@pytest.mark.asyncio
async def test_portfolio_route_groups_sites_by_region_with_audited_bill_totals(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(org_id):
        region_id = (await session.execute(text(
            "INSERT INTO regions (organization_id, name) VALUES (:o, :n) RETURNING id"),
            {"o": org_id, "n": f"Sudeste {suffix}"})).scalar()
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, region_id, name, area_m2) VALUES "
            "(:o, :r, 'Portfolio Site', 300) RETURNING id"), {"o": org_id, "r": region_id})).scalar()
        ua_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Prov', :a) RETURNING id"),
            {"o": org_id, "s": site_id, "a": f"ACC-{suffix}"})).scalar()
        ds_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'pf') RETURNING id"), {"o": org_id})).scalar()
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
            "(:o, :u, :b, '2026-01-01', '2026-01-10', 900.00, 600.000, :f, 'audited')"),
            {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id})
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            f"/dashboard/portfolio?start=2026-01-01&end=2026-01-01", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_empty"] is False
    region = next(r for r in body["regions"] if r["name"] == f"Sudeste {suffix}")
    site = region["sites"][0]
    assert site["name"] == "Portfolio Site"
    assert Decimal(site["total_consumption_kwh"]) == Decimal("600")
    assert Decimal(site["total_cost_amount"]) == Decimal("900.00")


@pytest.mark.asyncio
async def test_portfolio_route_is_empty_for_an_organization_with_no_sites(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/dashboard/portfolio", cookies={COOKIE_NAME: cookie})
    assert resp.json() == {"is_empty": True, "regions": []}


@pytest.mark.asyncio
async def test_portfolio_route_groups_a_site_without_a_region_under_sem_regiao(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async for session in tenant_scoped_session(org_id):
        await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Standalone Site', 50)"),
            {"o": org_id})
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/dashboard/portfolio", cookies={COOKIE_NAME: cookie})
    body = resp.json()
    no_region_bucket = next(r for r in body["regions"] if r["id"] is None)
    assert no_region_bucket["name"] == "Sem região"
    assert any(s["name"] == "Standalone Site" for s in no_region_bucket["sites"])
