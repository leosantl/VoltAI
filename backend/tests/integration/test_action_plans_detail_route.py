import uuid
from datetime import date, datetime, timedelta, timezone
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_action_plans_list_route import _insert_action_plan


@pytest.mark.asyncio
async def test_get_action_plan_detail_has_no_comparison_before_completion(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id = await _insert_action_plan(org_id, status="planned")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/action-plans/{plan_id}", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert resp.json()["intervention_comparison"] is None


@pytest.mark.asyncio
async def test_get_action_plan_detail_computes_estimated_not_verified_comparison_once_completed(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    now = datetime.now(timezone.utc)
    started_at = now - timedelta(days=200)
    completed_at = now - timedelta(days=10)
    plan_id = await _insert_action_plan(
        org_id, status="completed",
        due_date=(started_at + timedelta(days=60)).date())

    async for session in tenant_scoped_session(org_id):
        plan_row = (await session.execute(text(
            "SELECT recommendation_id FROM action_plans WHERE id = :p"), {"p": plan_id})).one()
        site_row = (await session.execute(text(
            "SELECT site_id FROM recommendations WHERE id = :r"),
            {"r": str(plan_row.recommendation_id)})).one()
        utility_account_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Concessionaria', '123') RETURNING id"),
            {"o": org_id, "s": str(site_row.site_id)})).scalar()
        data_source_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'comparison-test') RETURNING id"), {"o": org_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"),
            {"o": org_id, "d": data_source_id})).scalar()
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
            "RETURNING id"), {"o": org_id})).scalar()
        # Baseline months (before started_at): 1000 kWh/month audited.
        for i in range(3):
            month = (started_at - timedelta(days=30 * (i + 1))).date().replace(day=1)
            await session.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, "
                "ingestion_batch_id, reference_month, issue_date, total_amount, "
                "total_consumption, unit, source_file_id, status) VALUES "
                "(:o, :u, :b, :m, :m, 500.00, 1000.000, 'kWh', :f, 'audited')"),
                {"o": org_id, "u": utility_account_id, "b": batch_id, "m": month, "f": file_id})
        # Post months (at/after completed_at): 800 kWh/month audited (a reduction).
        for i in range(3):
            month = (completed_at + timedelta(days=30 * i)).date().replace(day=1)
            await session.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, "
                "ingestion_batch_id, reference_month, issue_date, total_amount, "
                "total_consumption, unit, source_file_id, status) VALUES "
                "(:o, :u, :b, :m, :m, 400.00, 800.000, 'kWh', :f, 'audited')"),
                {"o": org_id, "u": utility_account_id, "b": batch_id, "m": month, "f": file_id})
        await session.execute(text(
            "UPDATE action_plans SET started_at = :s, completed_at = :c WHERE id = :p"),
            {"s": started_at, "c": completed_at, "p": plan_id})
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/action-plans/{plan_id}", cookies={COOKIE_NAME: cookie})

    comparison = resp.json()["intervention_comparison"]
    assert comparison is not None
    assert comparison["label"] == "estimado, não confirmado"
    assert comparison["baseline_consumption_kwh"] == "3000.000"
    assert comparison["post_consumption_kwh"] == "2400.000"
    assert comparison["change_pct"] == "-20.00"
