import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session
from app.jobs.anomaly_detection import run_anomaly_detection_for_organization


async def _setup_site_with_spike(org_id: str) -> str:
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2, type) VALUES "
            "(:o, 'Spike Site', 100, 'store') RETURNING id"), {"o": org_id})).scalar()
        meter_id = (await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number) VALUES "
            "(:o, :s, 'MTR-1') RETURNING id"), {"o": org_id, "s": site_id})).scalar()
        today = date.today()
        for i in range(10):
            day = today - timedelta(days=9 - i)
            value = 250 if i == 9 else 100
            await session.execute(text(
                "INSERT INTO meter_readings (organization_id, meter_id, ts, value) VALUES "
                "(:o, :m, :ts, :v)"),
                {"o": org_id, "m": meter_id,
                 "ts": datetime(day.year, day.month, day.day, 12, tzinfo=timezone.utc), "v": value})
        await session.commit()
    return site_id


@pytest.mark.asyncio
async def test_job_persists_a_spike_anomaly_for_a_fresh_organization():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Anomaly Job Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    site_id = str(await _setup_site_with_spike(org_id))

    created = await run_anomaly_detection_for_organization(org_id)
    assert created >= 1

    async for session in tenant_scoped_session(org_id):
        rows = (await session.execute(text(
            "SELECT anomaly_type, severity, status, site_id FROM anomalies WHERE site_id = :s"),
            {"s": site_id})).all()
    assert any(r.anomaly_type == "spike" for r in rows)
    assert all(str(r.site_id) == site_id for r in rows)


@pytest.mark.asyncio
async def test_job_is_idempotent_and_never_duplicates_an_open_anomaly():
    org_id = None
    async for session in tenant_scoped_session(None):
        org_id = str((await session.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Anomaly Job Idem Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar())
        await session.commit()
    await _setup_site_with_spike(org_id)

    first_run = await run_anomaly_detection_for_organization(org_id)
    second_run = await run_anomaly_detection_for_organization(org_id)
    assert first_run >= 1
    assert second_run == 0  # same open anomaly already exists for the same site/type/period
