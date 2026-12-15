from datetime import date
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_recommendations_list_route import _insert_recommendation
from tests.integration.test_action_plans_create_route import _admin_user_id
from tests.integration.test_baselines_create_route import _insert_audited_bill


async def _insert_completed_plan_with_baseline(org_id: str) -> tuple[str, str, str]:
    """A plan already `completed`, with a baseline of 3000.000 kWh and 2400.000 kWh of audited
    post-intervention bills already sitting in its fixed measurement window -- this plan's own
    worked example (600.000 kWh estimated savings) reused across every measurement-creation test."""
    reco_id = await _insert_recommendation(org_id, status="approved")
    admin_user_id = await _admin_user_id()
    completed_at = date.today()
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "SELECT site_id FROM recommendations WHERE id = :r"), {"r": reco_id})).scalar()
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date, status, started_at, completed_at) VALUES "
            "(:o, :r, 'Plano', :u, '2027-06-01', 'completed', :c, :c) RETURNING id"),
            {"o": org_id, "r": reco_id, "u": admin_user_id, "c": completed_at})).scalar()
        baseline_id = (await session.execute(text(
            "INSERT INTO baselines (organization_id, site_id, action_plan_id, "
            "period_start, period_end, baseline_consumption) VALUES "
            "(:o, :s, :p, '2026-01-01', '2026-04-01', 3000.000) RETURNING id"),
            {"o": org_id, "s": site_id, "p": plan_id})).scalar()
        await session.commit()
    period_start = completed_at.replace(day=1)
    await _insert_audited_bill(org_id, str(site_id), period_start, 2400)
    return str(plan_id), str(site_id), str(baseline_id)


@pytest.mark.asyncio
async def test_create_savings_measurement_computes_estimated_savings_without_adjustment(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _, baseline_id = await _insert_completed_plan_with_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/savings-measurements",
                                  json={}, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    assert body["baseline_id"] == baseline_id
    assert body["baseline_consumption"] == "3000.000"
    assert body["adjusted_baseline_consumption"] is None
    assert body["adjustment_label"] == "não ajustado"
    assert body["actual_consumption"] == "2400.000"
    assert body["estimated_savings"] == "600.000"
    assert body["verified_savings"] is None
    assert body["savings_type"] == "estimated"


@pytest.mark.asyncio
async def test_create_savings_measurement_applies_a_documented_adjustment(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _, _ = await _insert_completed_plan_with_baseline(org_id)

    payload = {
        "adjustment_factors": {
            "source": "INMET normal climatológica 1991-2020, ajuste manual pelo gestor",
            "factors": {"clima_pct": "5.00"},
        },
        "evidence_file_ids": [],
    }
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/savings-measurements",
                                  json=payload, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    # baseline 3000 * 1.05 = 3150; 3150 - 2400 = 750
    assert body["adjusted_baseline_consumption"] == "3150.000"
    assert body["adjustment_label"] == "ajustado"
    assert body["estimated_savings"] == "750.000"


@pytest.mark.asyncio
async def test_create_savings_measurement_rejects_an_adjustment_without_a_source(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _, _ = await _insert_completed_plan_with_baseline(org_id)

    payload = {"adjustment_factors": {"factors": {"clima_pct": "5.00"}}}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/savings-measurements",
                                  json=payload, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_savings_measurement_409s_when_the_plan_is_not_completed(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")
    admin_user_id = await _admin_user_id()
    async for session in tenant_scoped_session(org_id):
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date) VALUES (:o, :r, 'Plano', :u, '2027-06-01') RETURNING id"),
            {"o": org_id, "r": reco_id, "u": admin_user_id})).scalar()
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/savings-measurements", json={},
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_create_savings_measurement_409s_when_there_is_no_baseline(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")
    admin_user_id = await _admin_user_id()
    async for session in tenant_scoped_session(org_id):
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date, status, completed_at) VALUES "
            "(:o, :r, 'Plano', :u, '2027-06-01', 'completed', now()) RETURNING id"),
            {"o": org_id, "r": reco_id, "u": admin_user_id})).scalar()
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/savings-measurements", json={},
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_create_savings_measurement_409s_when_the_post_window_has_no_audited_bills(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")
    admin_user_id = await _admin_user_id()
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "SELECT site_id FROM recommendations WHERE id = :r"), {"r": reco_id})).scalar()
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date, status, completed_at) VALUES "
            "(:o, :r, 'Plano', :u, '2027-06-01', 'completed', now()) RETURNING id"),
            {"o": org_id, "r": reco_id, "u": admin_user_id})).scalar()
        await session.execute(text(
            "INSERT INTO baselines (organization_id, site_id, action_plan_id, "
            "period_start, period_end, baseline_consumption) VALUES "
            "(:o, :s, :p, '2026-01-01', '2026-04-01', 3000.000)"),
            {"o": org_id, "s": site_id, "p": plan_id})
        await session.commit()
    # No audited bills inserted at all -- the post window is empty.

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/savings-measurements", json={},
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
