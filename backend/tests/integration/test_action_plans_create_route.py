import uuid
from datetime import date, timedelta
from decimal import Decimal
import pytest
from dateutil.relativedelta import relativedelta
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from app.analytics.baseline_calculation import BASELINE_WINDOW_MONTHS
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.models.user import User
from app.seed import DEMO_USER_EMAIL
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_recommendations_list_route import _insert_recommendation


async def _admin_user_id() -> str:
    """Resolves the seeded demo admin by email, never by an unfiltered `LIMIT 1` -- the `users`
    table accumulates rows from other tests (e.g. cross-org isolation fixtures), so `select(User.id)
    .limit(1)` is order-dependent and must not be used in new test code."""
    async with AsyncSessionLocal() as session:
        admin = (await session.execute(
            select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        return str(admin.id)


@pytest.mark.asyncio
async def test_create_action_plan_requires_an_approved_recommendation(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="proposed")  # not yet approved

    async for session in tenant_scoped_session(org_id):
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        await session.commit()

    due_date = (date.today() + timedelta(days=30)).isoformat()
    payload = {"recommendation_id": reco_id, "title": "Plano",
               "owner_user_id": str(admin_user_id), "due_date": due_date}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/action-plans", json=payload, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_create_action_plan_succeeds_for_an_approved_recommendation_and_bumps_its_status(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")
    async for session in tenant_scoped_session(org_id):
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        await session.commit()

    due_date = (date.today() + timedelta(days=30)).isoformat()
    payload = {"recommendation_id": reco_id, "title": "Trocar lampadas",
               "owner_user_id": str(admin_user_id), "due_date": due_date}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/action-plans", json=payload, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "planned"
    assert body["recommendation_id"] == reco_id

    async for session in tenant_scoped_session(org_id):
        row = (await session.execute(text(
            "SELECT status FROM recommendations WHERE id = :r"), {"r": reco_id})).one()
    assert row.status == "in_progress"


@pytest.mark.asyncio
async def test_create_action_plan_rejects_a_past_due_date(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")
    async for session in tenant_scoped_session(org_id):
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        await session.commit()

    past_due = (date.today() - timedelta(days=1)).isoformat()
    payload = {"recommendation_id": reco_id, "title": "Plano", "owner_user_id": str(admin_user_id),
               "due_date": past_due}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/action-plans", json=payload, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422


async def _insert_audited_bills_for_site(org_id: str, site_id: str, months_and_kwh: list) -> None:
    async for session in tenant_scoped_session(org_id):
        data_source_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'baseline-hook-test') RETURNING id"), {"o": org_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"),
            {"o": org_id, "d": data_source_id})).scalar()
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
            "RETURNING id"), {"o": org_id})).scalar()
        utility_account_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Concessionaria', '123') RETURNING id"),
            {"o": org_id, "s": site_id})).scalar()
        for month, kwh in months_and_kwh:
            await session.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, "
                "ingestion_batch_id, reference_month, issue_date, total_amount, "
                "total_consumption, unit, source_file_id, status) VALUES "
                "(:o, :u, :b, :m, :m, 400.00, :k, 'kWh', :f, 'audited')"),
                {"o": org_id, "u": utility_account_id, "b": batch_id, "m": month, "k": kwh,
                 "f": file_id})
        await session.commit()


@pytest.mark.asyncio
async def test_create_action_plan_auto_creates_a_baseline_from_audited_history(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "SELECT site_id FROM recommendations WHERE id = :r"), {"r": reco_id})).scalar()
        await session.commit()
    admin_user_id = await _admin_user_id()

    # Three bill dates placed well inside the production [period_start, period_end) window --
    # not approximated via 30-day blocks (that approximation drifts outside the window whenever
    # today's day-of-month isn't 1, since period_start keeps today's own day-of-month).
    today = date.today()
    period_start = today - relativedelta(months=BASELINE_WINDOW_MONTHS)
    months = [period_start + timedelta(days=5), period_start + timedelta(days=35),
              period_start + timedelta(days=65)]
    await _insert_audited_bills_for_site(
        org_id, str(site_id), [(m, k) for m, k in zip(months, [Decimal("1000.000"),
                                                                Decimal("1100.000"),
                                                                Decimal("900.000")])])

    due_date = (today + timedelta(days=30)).isoformat()
    payload = {"recommendation_id": reco_id, "title": "Trocar lampadas",
               "owner_user_id": str(admin_user_id), "due_date": due_date}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/action-plans", json=payload, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    assert body["baseline"] is not None
    assert body["baseline"]["baseline_consumption"] == "3000.000"
    assert body["baseline"]["method"] == "IPMVP_A"


@pytest.mark.asyncio
async def test_create_action_plan_succeeds_with_a_null_baseline_when_site_has_no_audited_history(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")  # fresh site, zero bills
    admin_user_id = await _admin_user_id()

    due_date = (date.today() + timedelta(days=30)).isoformat()
    payload = {"recommendation_id": reco_id, "title": "Plano", "owner_user_id": str(admin_user_id),
               "due_date": due_date}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/action-plans", json=payload, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201  # plan creation never blocks on missing billing history
    assert resp.json()["baseline"] is None
