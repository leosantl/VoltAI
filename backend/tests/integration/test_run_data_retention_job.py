import json
import uuid
from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session
from app.jobs.data_retention import enforce_retention_for_organization


async def _make_org_with_policy(policy: dict) -> str:
    # NOTE (plan divergence, documented in the final report): asyncpg's raw-text() query path
    # cannot bind a Python dict directly against a JSONB column (it has no implicit JSON codec
    # for bound parameters the way psycopg2 does) -- this codebase's own established idiom for a
    # raw-SQL JSONB literal (test_migration_organizations_retention_and_platform.py) embeds the
    # JSON string directly in the SQL with an explicit ::jsonb cast instead of binding a dict.
    async for session in tenant_scoped_session(None):
        org_id = (await session.execute(text(
            "INSERT INTO organizations (name, retention_policy) VALUES (:n, CAST(:p AS jsonb)) "
            "RETURNING id"),
            {"n": f"Retention Org {uuid.uuid4()}", "p": json.dumps(policy)})).scalar()
        await session.commit()
    return str(org_id)


async def _seed_meter_reading(org_id: str, ts: datetime) -> str:
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Ret Site', 10) "
            "RETURNING id"), {"o": org_id})).scalar()
        meter_id = (await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, meter_type, unit) "
            "VALUES (:o, :s, :sn, 'submeter', 'kWh') RETURNING id"),
            {"o": org_id, "s": site_id, "sn": f"SN-{uuid.uuid4()}"})).scalar()
        reading_id = (await session.execute(text(
            "INSERT INTO meter_readings (organization_id, meter_id, ts, value, unit, "
            "reading_type) VALUES (:o, :m, :ts, 1.0, 'kWh', 'interval') RETURNING id"),
            {"o": org_id, "m": meter_id, "ts": ts})).scalar()
        await session.commit()
    return str(reading_id)


@pytest.mark.asyncio
async def test_job_deletes_meter_readings_older_than_the_configured_cutoff_only():
    org_id = await _make_org_with_policy({"meter_readings_days": 30})
    now = datetime.now(timezone.utc)
    await _seed_meter_reading(org_id, now - timedelta(days=60))
    new_reading = await _seed_meter_reading(org_id, now - timedelta(days=1))

    deleted = await enforce_retention_for_organization(org_id)
    assert deleted == {"meter_readings": 1, "notifications": 0}

    async for session in tenant_scoped_session(org_id):
        remaining = (await session.execute(text("SELECT id FROM meter_readings"))).scalars().all()
    assert [str(r) for r in remaining] == [new_reading]


@pytest.mark.asyncio
async def test_running_for_org_a_never_deletes_org_bs_old_rows():
    org_a = await _make_org_with_policy({"meter_readings_days": 30})
    org_b = await _make_org_with_policy({"meter_readings_days": 30})
    now = datetime.now(timezone.utc)
    await _seed_meter_reading(org_a, now - timedelta(days=60))
    old_reading_b = await _seed_meter_reading(org_b, now - timedelta(days=60))

    await enforce_retention_for_organization(org_a)

    async for session in tenant_scoped_session(org_b):
        still_there = (await session.execute(
            text("SELECT id FROM meter_readings WHERE id = :r"), {"r": old_reading_b})).first()
    assert still_there is not None


@pytest.mark.asyncio
async def test_job_is_idempotent_a_second_run_deletes_nothing_more():
    org_id = await _make_org_with_policy({"meter_readings_days": 30})
    now = datetime.now(timezone.utc)
    await _seed_meter_reading(org_id, now - timedelta(days=60))

    first = await enforce_retention_for_organization(org_id)
    second = await enforce_retention_for_organization(org_id)
    assert first == {"meter_readings": 1, "notifications": 0}
    assert second == {"meter_readings": 0, "notifications": 0}


@pytest.mark.asyncio
async def test_default_empty_policy_never_deletes_anything_fail_open():
    org_id = await _make_org_with_policy({})
    now = datetime.now(timezone.utc)
    await _seed_meter_reading(org_id, now - timedelta(days=3650))

    deleted = await enforce_retention_for_organization(org_id)
    assert deleted == {"meter_readings": 0, "notifications": 0}
