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


async def _seed_site_with_bill(org_id, name, total_amount, total_consumption):
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, :n, 100) RETURNING id"),
            {"o": org_id, "n": name})).scalar()
        ua_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Prov', :a) RETURNING id"),
            {"o": org_id, "s": site_id, "a": f"ACC-{uuid.uuid4()}"})).scalar()
        ds_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'exec') RETURNING id"), {"o": org_id})).scalar()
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
            "(:o, :u, :b, '2026-01-01', '2026-01-10', :amt, :cons, :f, 'audited')"),
            {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id, "amt": total_amount, "cons": total_consumption})
        await session.commit()
    return site_id


@pytest.mark.asyncio
async def test_executive_route_ranks_sites_by_audited_cost_descending(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    await _seed_site_with_bill(org_id, f"Loja Pequena {uuid.uuid4()}", "900.00", "500.000")
    await _seed_site_with_bill(org_id, f"Loja Grande {uuid.uuid4()}", "3000.00", "1800.000")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            "/dashboard/executive?start=2026-01-01&end=2026-01-01", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_empty"] is False
    assert len(body["ranking"]) == 2
    assert body["ranking"][0]["rank"] == 1
    assert "Grande" in body["ranking"][0]["site_name"]
    assert Decimal(body["ranking"][0]["total_cost_amount"]) == Decimal("3000.00")
    assert Decimal(body["total_cost_amount"]) == Decimal("3900.00")
    assert Decimal(body["total_consumption_kwh"]) == Decimal("2300.000")


@pytest.mark.asyncio
async def test_executive_route_is_empty_for_an_organization_with_no_sites(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/dashboard/executive", cookies={COOKIE_NAME: cookie})
    assert resp.json() == {"is_empty": True, "ranking": [], "total_cost_amount": None,
                            "total_consumption_kwh": None}


@pytest.mark.asyncio
async def test_executive_route_is_empty_when_sites_exist_but_none_has_an_audited_bill(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async for session in tenant_scoped_session(org_id):
        await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'No Bill Site', 10)"),
            {"o": org_id})
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/dashboard/executive", cookies={COOKIE_NAME: cookie})
    assert resp.json()["is_empty"] is True
