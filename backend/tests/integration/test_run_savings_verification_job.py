import uuid
from datetime import date, datetime, timedelta, timezone
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session
from app.jobs.savings_verification import verify_eligible_savings_measurements_for_organization


async def _setup_estimated_measurement(org_id: str, completed_days_ago: int) -> tuple[str, str]:
    """Builds one completed action_plan with a baseline and an `estimated` savings_measurement
    whose fixed [period_start, period_end) window already has 2400.000 kWh of audited bills --
    mirroring this plan's own worked example (baseline 3000.000, actual 2400.000, savings
    600.000)."""
    now = datetime.now(timezone.utc)
    completed_at = now - timedelta(days=completed_days_ago)
    period_start = completed_at.date().replace(day=1)
    period_end = period_start + timedelta(days=90)  # test-local approximation of +3 months

    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES "
            "(:o, 'Verify Site', 100) RETURNING id"), {"o": org_id})).scalar()
        reco_id = (await session.execute(text(
            "INSERT INTO recommendations (organization_id, site_id, title, "
            "estimated_savings_amount, confidence, priority_score, status) VALUES "
            "(:o, :s, 'Teste', 100.00, 0.8, 40.000, 'approved') RETURNING id"),
            {"o": org_id, "s": site_id})).scalar()
        user_id = (await session.execute(text(
            f"INSERT INTO users (email) VALUES ('verify-{uuid.uuid4()}@test.local') "
            "RETURNING id"))).scalar()
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date, status, started_at, completed_at) VALUES "
            "(:o, :r, 'Plano', :u, '2027-01-01', 'completed', :c, :c) RETURNING id"),
            {"o": org_id, "r": reco_id, "u": user_id, "c": completed_at})).scalar()
        baseline_id = (await session.execute(text(
            "INSERT INTO baselines (organization_id, site_id, action_plan_id, "
            "period_start, period_end, baseline_consumption) VALUES "
            "(:o, :s, :p, '2026-01-01', '2026-04-01', 3000.000) RETURNING id"),
            {"o": org_id, "s": site_id, "p": plan_id})).scalar()
        data_source_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'verify-test') RETURNING id"), {"o": org_id})).scalar()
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
        await session.execute(text(
            "INSERT INTO energy_bills (organization_id, utility_account_id, ingestion_batch_id, "
            "reference_month, issue_date, total_amount, total_consumption, unit, "
            "source_file_id, status) VALUES "
            "(:o, :u, :b, :m, :m, 400.00, 2400.000, 'kWh', :f, 'audited')"),
            {"o": org_id, "u": utility_account_id, "b": batch_id, "m": period_start, "f": file_id})
        measurement_id = (await session.execute(text(
            "INSERT INTO savings_measurements (organization_id, action_plan_id, baseline_id, "
            "method, period_start, period_end, baseline_consumption, actual_consumption, "
            "estimated_savings) VALUES "
            "(:o, :p, :b, 'IPMVP_A', :ps, :pe, 3000.000, 2400.000, 600.000) RETURNING id"),
            {"o": org_id, "p": plan_id, "b": baseline_id, "ps": period_start, "pe": period_end}
        )).scalar()
        await session.commit()
    return str(plan_id), str(measurement_id)


@pytest.mark.asyncio
async def test_job_verifies_an_eligible_measurement_in_place():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Verify Job Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    _, measurement_id = await _setup_estimated_measurement(org_id, completed_days_ago=95)

    verified = await verify_eligible_savings_measurements_for_organization(org_id)
    assert verified == 1

    async for session in tenant_scoped_session(org_id):
        row = (await session.execute(text(
            "SELECT savings_type, verified_savings, actual_consumption FROM "
            "savings_measurements WHERE id = :m"), {"m": measurement_id})).one()
    assert row.savings_type == "verified"
    assert row.verified_savings == 600  # same window, same bills -> same savings number
    assert row.actual_consumption == 2400


@pytest.mark.asyncio
async def test_job_skips_a_measurement_not_yet_eligible():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Verify Job NotYet Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    _, measurement_id = await _setup_estimated_measurement(org_id, completed_days_ago=10)

    verified = await verify_eligible_savings_measurements_for_organization(org_id)
    assert verified == 0

    async for session in tenant_scoped_session(org_id):
        row = (await session.execute(text(
            "SELECT savings_type FROM savings_measurements WHERE id = :m"),
            {"m": measurement_id})).one()
    assert row.savings_type == "estimated"


@pytest.mark.asyncio
async def test_job_is_idempotent_and_never_reverifies_an_already_verified_row():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Verify Job Idem Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    await _setup_estimated_measurement(org_id, completed_days_ago=95)

    first_run = await verify_eligible_savings_measurements_for_organization(org_id)
    second_run = await verify_eligible_savings_measurements_for_organization(org_id)
    assert first_run == 1
    assert second_run == 0  # already 'verified': no longer matches the job's own WHERE clause
