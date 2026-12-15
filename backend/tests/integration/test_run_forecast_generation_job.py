import uuid
from datetime import date
import pytest
from sqlalchemy import select, text
from app.db import tenant_scoped_session
from app.jobs.forecast_generation import run_forecast_generation_for_organization
from app.models.forecast import Forecast


async def _seed_site_with_monthly_bills(org_id: str, months: list[tuple[str, str, str]]) -> str:
    """months: list of (reference_month 'YYYY-MM-01', total_amount, total_consumption)."""
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Forecast Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        ua_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Prov', :a) RETURNING id"),
            {"o": org_id, "s": site_id, "a": f"ACC-{uuid.uuid4()}"})).scalar()
        ds_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'forecast-seed') RETURNING id"), {"o": org_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_id, "d": ds_id})).scalar()
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
            "RETURNING id"), {"o": org_id})).scalar()
        for ref_month, amount, consumption in months:
            await session.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, "
                "ingestion_batch_id, reference_month, issue_date, total_amount, "
                "total_consumption, source_file_id, status) VALUES "
                "(:o, :u, :b, :rm, :rm, :amt, :cons, :f, 'audited')"),
                {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id,
                 "rm": date.fromisoformat(ref_month), "amt": amount, "cons": consumption})
        await session.commit()
    return str(site_id)


@pytest.mark.asyncio
async def test_job_persists_monthly_and_annual_forecasts_for_a_fresh_organization():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Forecast Job Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()

    months = [(f"2025-{m:02d}-01", str(100 + m * 10), str(1000 + m * 100)) for m in range(1, 7)]
    site_id = await _seed_site_with_monthly_bills(org_id, months)

    created = await run_forecast_generation_for_organization(org_id)
    assert created >= 1

    async for session in tenant_scoped_session(org_id):
        rows = (await session.execute(
            select(Forecast).where(Forecast.site_id == site_id)
        )).scalars().all()
    assert any(f.metric == "consumption" and f.horizon == "monthly" for f in rows)
    assert any(f.metric == "consumption" and f.horizon == "annual" for f in rows)
    assert any(f.metric == "cost" and f.horizon == "monthly" for f in rows)
    assert all(str(f.site_id) == site_id for f in rows)
    assert all(f.confidence_low is not None and f.confidence_high is not None for f in rows)
    assert all(f.scenario_id is None for f in rows)


@pytest.mark.asyncio
async def test_job_produces_no_demand_forecast_for_a_site_with_no_demand_readings():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Forecast No Demand Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    months = [(f"2025-{m:02d}-01", str(100 + m * 10), str(1000 + m * 100)) for m in range(1, 7)]
    site_id = await _seed_site_with_monthly_bills(org_id, months)

    await run_forecast_generation_for_organization(org_id)

    async for session in tenant_scoped_session(org_id):
        rows = (await session.execute(
            select(Forecast).where(Forecast.site_id == site_id, Forecast.metric == "demand")
        )).scalars().all()
    assert rows == []  # no meter_readings with reading_type='demand' -> no opinion, not a guess


@pytest.mark.asyncio
async def test_job_replaces_base_rows_instead_of_duplicating_them_on_a_second_run():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Forecast Job Replace Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    months = [(f"2025-{m:02d}-01", str(100 + m * 10), str(1000 + m * 100)) for m in range(1, 7)]
    site_id = await _seed_site_with_monthly_bills(org_id, months)

    first_count = await run_forecast_generation_for_organization(org_id)
    second_count = await run_forecast_generation_for_organization(org_id)
    assert first_count == second_count  # same inputs -> same number of rows recomputed, not doubled

    async for session in tenant_scoped_session(org_id):
        rows = (await session.execute(
            select(Forecast).where(Forecast.site_id == site_id, Forecast.metric == "consumption",
                                     Forecast.horizon == "monthly")
        )).scalars().all()
    assert len(rows) == 6  # FORECAST_HORIZON_MONTHS, not 12 (which would mean duplication)
