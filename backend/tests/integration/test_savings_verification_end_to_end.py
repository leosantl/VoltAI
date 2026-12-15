"""End-to-end coverage for the estimated->verified path: a savings_measurement created through
the real HTTP route (Task 22) is later flipped to `verified` by the real verification job
(Task 15), proving the two halves (built by separate agents in Fase 9 Parte C) actually compose,
not just that each passes its own isolated unit tests."""
from datetime import date, datetime, timedelta, timezone
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from app.jobs.savings_verification import verify_eligible_savings_measurements_for_organization
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_recommendations_list_route import _insert_recommendation
from tests.integration.test_action_plans_create_route import _admin_user_id
from tests.integration.test_baselines_create_route import _insert_audited_bill


async def _insert_completed_plan_with_baseline_completed_days_ago(
    org_id: str, completed_days_ago: int,
) -> tuple[str, str]:
    """Same worked example as test_savings_measurements_create_route.py's own fixture (baseline
    3000.000 kWh, 2400.000 kWh of audited post-intervention bills -> 600.000 kWh estimated
    savings), but with a `completed_at` far enough in the past to later be eligible for the
    verification job (VERIFICATION_ELIGIBILITY_DAYS == 90)."""
    reco_id = await _insert_recommendation(org_id, status="approved")
    admin_user_id = await _admin_user_id()
    completed_at = datetime.now(timezone.utc) - timedelta(days=completed_days_ago)
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "SELECT site_id FROM recommendations WHERE id = :r"), {"r": reco_id})).scalar()
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date, status, started_at, completed_at) VALUES "
            "(:o, :r, 'Plano', :u, '2027-06-01', 'completed', :c, :c) RETURNING id"),
            {"o": org_id, "r": reco_id, "u": admin_user_id, "c": completed_at})).scalar()
        await session.execute(text(
            "INSERT INTO baselines (organization_id, site_id, action_plan_id, "
            "period_start, period_end, baseline_consumption) VALUES "
            "(:o, :s, :p, '2026-01-01', '2026-04-01', 3000.000)"),
            {"o": org_id, "s": site_id, "p": plan_id})
        await session.commit()
    period_start = completed_at.date().replace(day=1)
    await _insert_audited_bill(org_id, str(site_id), period_start, 2400)
    return str(plan_id), str(site_id)


@pytest.mark.asyncio
async def test_a_measurement_created_via_http_is_verified_in_place_by_the_job(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _ = await _insert_completed_plan_with_baseline_completed_days_ago(
        org_id, completed_days_ago=95)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/savings-measurements",
                                  json={}, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 201
    body = resp.json()
    assert body["savings_type"] == "estimated"
    assert body["estimated_savings"] == "600.000"
    assert body["verified_savings"] is None
    measurement_id = body["id"]

    verified_count = await verify_eligible_savings_measurements_for_organization(org_id)
    assert verified_count == 1

    async for session in tenant_scoped_session(org_id):
        row = (await session.execute(text(
            "SELECT savings_type, verified_savings, estimated_savings FROM "
            "savings_measurements WHERE id = :m"), {"m": measurement_id})).one()
    assert row.savings_type == "verified"
    assert row.verified_savings == 600
    # the estimated figure from the HTTP-created row is untouched -- the job only ever fills in
    # verified_savings and flips savings_type, it never overwrites the original estimate.
    assert row.estimated_savings == 600


@pytest.mark.asyncio
async def test_a_measurement_created_via_http_is_not_yet_verified_before_eligibility(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _ = await _insert_completed_plan_with_baseline_completed_days_ago(
        org_id, completed_days_ago=10)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/action-plans/{plan_id}/savings-measurements",
                                  json={}, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 201
    measurement_id = resp.json()["id"]

    verified_count = await verify_eligible_savings_measurements_for_organization(org_id)
    assert verified_count == 0

    async for session in tenant_scoped_session(org_id):
        row = (await session.execute(text(
            "SELECT savings_type, verified_savings FROM savings_measurements WHERE id = :m"),
            {"m": measurement_id})).one()
    assert row.savings_type == "estimated"
    assert row.verified_savings is None
