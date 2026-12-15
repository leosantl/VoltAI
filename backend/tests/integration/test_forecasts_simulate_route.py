import uuid
from datetime import date, datetime, timezone
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_forecasts_list_route import _admin_cookie


async def _seed_site_with_bills_and_readings(org_id: str) -> str:
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Scenario Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        ua_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Prov', :a) RETURNING id"),
            {"o": org_id, "s": site_id, "a": f"ACC-{uuid.uuid4()}"})).scalar()
        meter_id = (await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number) VALUES "
            "(:o, :s, 'MTR-SCN') RETURNING id"), {"o": org_id, "s": site_id})).scalar()
        ds_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'scenario-seed') RETURNING id"), {"o": org_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_id, "d": ds_id})).scalar()
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
            "RETURNING id"), {"o": org_id})).scalar()

        for m in range(1, 7):
            ref_month = f"2025-{m:02d}-01"
            await session.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, "
                "ingestion_batch_id, reference_month, issue_date, total_amount, "
                "total_consumption, source_file_id, status) VALUES "
                "(:o, :u, :b, :rm, :rm, :amt, :cons, :f, 'audited')"),
                {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id,
                 "rm": date.fromisoformat(ref_month),
                 "amt": str(100 + m * 10), "cons": str(1000 + m * 100)})
            # A day reading (hour 12) and a night reading (hour 2) per month, so a night_share
            # can be computed for every one of the 6 historical months.
            await session.execute(text(
                "INSERT INTO meter_readings (organization_id, meter_id, ts, value) VALUES "
                "(:o, :m, :ts, 80)"),
                {"o": org_id, "m": meter_id, "ts": datetime(2025, m, 15, 12, tzinfo=timezone.utc)})
            await session.execute(text(
                "INSERT INTO meter_readings (organization_id, meter_id, ts, value) VALUES "
                "(:o, :m, :ts, 20)"),
                {"o": org_id, "m": meter_id, "ts": datetime(2025, m, 15, 2, tzinfo=timezone.utc)})
        await session.commit()
    return str(site_id)


@pytest.mark.asyncio
async def test_simulate_creates_a_new_scenario_with_its_own_scenario_id(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    site_id = await _seed_site_with_bills_and_readings(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/forecasts/simulate", json={
            "site_id": site_id, "metric": "consumption", "horizon": "monthly",
            "adjustment_type": "night_consumption_reduction", "reduction_pct": "15",
        }, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["scenario_id"] is not None
    assert len(body["forecasts"]) >= 1
    assert all(f["scenario_id"] == body["scenario_id"] for f in body["forecasts"])
    assert all(f["confidence_low"] is not None and f["confidence_high"] is not None
               for f in body["forecasts"])


@pytest.mark.asyncio
async def test_simulate_rejects_a_site_with_no_meter_readings(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async for session in tenant_scoped_session(org_id):
        bare_site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Bare Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/forecasts/simulate", json={
            "site_id": str(bare_site_id), "metric": "consumption", "horizon": "monthly",
            "adjustment_type": "night_consumption_reduction", "reduction_pct": "15",
        }, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_simulate_rejects_an_out_of_range_reduction_pct(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    site_id = await _seed_site_with_bills_and_readings(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/forecasts/simulate", json={
            "site_id": site_id, "metric": "consumption", "horizon": "monthly",
            "adjustment_type": "night_consumption_reduction", "reduction_pct": "150",
        }, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_simulate_rejects_an_unsupported_adjustment_type(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    site_id = await _seed_site_with_bills_and_readings(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/forecasts/simulate", json={
            "site_id": site_id, "metric": "consumption", "horizon": "monthly",
            "adjustment_type": "demand_charge_renegotiation", "reduction_pct": "15",
        }, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 422
