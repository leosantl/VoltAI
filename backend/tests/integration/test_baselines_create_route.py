import uuid
from datetime import date
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from app.models.user import User
from app.seed import DEMO_USER_EMAIL
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_recommendations_list_route import _insert_recommendation
from tests.integration.test_action_plans_create_route import _admin_user_id, _insert_audited_bills_for_site


async def _insert_plan_without_baseline(org_id: str) -> tuple[str, str]:
    reco_id = await _insert_recommendation(org_id, status="approved")
    admin_user_id = await _admin_user_id()
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "SELECT site_id FROM recommendations WHERE id = :r"), {"r": reco_id})).scalar()
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date) VALUES (:o, :r, 'Plano', :u, '2027-06-01') RETURNING id"),
            {"o": org_id, "r": reco_id, "u": admin_user_id})).scalar()
        await session.commit()
    return str(plan_id), str(site_id)


async def _insert_audited_bill(org_id: str, site_id: str, month: date, kwh) -> None:
    from decimal import Decimal
    await _insert_audited_bills_for_site(org_id, site_id, [(month, Decimal(kwh))])


@pytest.mark.asyncio
async def test_create_baseline_inserts_a_new_row_from_audited_history(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, site_id = await _insert_plan_without_baseline(org_id)
    await _insert_audited_bill(org_id, site_id, date.today().replace(day=1), 1000)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    assert body["action_plan_id"] == plan_id
    assert body["baseline_consumption"] == "1000.000"
    assert body["method"] == "IPMVP_A"


@pytest.mark.asyncio
async def test_create_baseline_409s_when_there_is_no_audited_history_in_the_window(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _ = await _insert_plan_without_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_create_baseline_for_an_unknown_action_plan_404s(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{uuid.uuid4()}/baselines",
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_create_baseline_twice_inserts_two_rows_never_overwriting_the_first(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, site_id = await _insert_plan_without_baseline(org_id)
    await _insert_audited_bill(org_id, site_id, date.today().replace(day=1), 1000)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        first = await client.post(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})
        second = await client.post(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})

    assert first.status_code == 201 and second.status_code == 201
    assert first.json()["id"] != second.json()["id"]  # M6-1: history preserved, never overwritten
