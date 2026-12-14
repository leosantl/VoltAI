import uuid
from datetime import datetime
from decimal import Decimal
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select, text
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id), str(membership.organization_id)


async def _seed_site_with_equipment_readings(org_id: str, suffix):
    site_id = meter_id = None
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Equip Site', 500) "
            "RETURNING id"), {"o": org_id})).scalar()
        meter_id = (await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, meter_type, unit) "
            "VALUES (:o, :s, :sn, 'equipment', 'kWh') RETURNING id"),
            {"o": org_id, "s": site_id, "sn": f"EQ-{suffix}"})).scalar()
        for ts, value in (("2026-01-15T00:00:00+00:00", "100.000"), ("2026-03-15T00:00:00+00:00", "80.000")):
            await session.execute(text(
                "INSERT INTO meter_readings (organization_id, meter_id, ts, value, unit) "
                "VALUES (:o, :m, :t, :v, 'kWh')"),
                {"o": org_id, "m": meter_id, "t": datetime.fromisoformat(ts), "v": value})
        await session.commit()
    return site_id, meter_id


@pytest.mark.asyncio
async def test_equipment_dashboard_returns_real_monthly_sums_per_meter(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    site_id, meter_id = await _seed_site_with_equipment_readings(org_id, suffix)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            f"/dashboard/consumption/equipment?site_id={site_id}&start=2026-01-01&end=2026-03-01",
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["is_empty"] is False
    assert len(body["equipment"]) == 1
    equipment = body["equipment"][0]
    assert equipment["meter_id"] == str(meter_id)
    points_by_period = {p["period"]: p for p in equipment["current_period"]}
    assert Decimal(points_by_period["2026-01"]["consumption_kwh"]) == Decimal("100")
    assert Decimal(points_by_period["2026-03"]["consumption_kwh"]) == Decimal("80")


@pytest.mark.asyncio
async def test_equipment_dashboard_is_empty_when_the_site_has_no_equipment_meters(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    site_id = None
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'No Equip Site', 10) "
            "RETURNING id"), {"o": org_id})).scalar()
        await session.execute(text(
            "INSERT INTO meters (organization_id, site_id, serial_number, meter_type, unit) "
            "VALUES (:o, :s, 'MTR-UB', 'utility_billing', 'kWh')"), {"o": org_id, "s": site_id})
        await session.commit()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/dashboard/consumption/equipment?site_id={site_id}", cookies={COOKIE_NAME: cookie})
    body = resp.json()
    assert body == {"site_id": str(site_id), "is_empty": True, "equipment": []}


@pytest.mark.asyncio
async def test_equipment_dashboard_shows_a_gap_for_a_month_with_no_readings(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    site_id, _ = await _seed_site_with_equipment_readings(org_id, suffix)  # Jan + Mar only, no Feb

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            f"/dashboard/consumption/equipment?site_id={site_id}&start=2026-01-01&end=2026-03-01",
            cookies={COOKIE_NAME: cookie},
        )
    body = resp.json()
    points_by_period = {p["period"]: p for p in body["equipment"][0]["current_period"]}
    assert points_by_period["2026-02"]["has_data"] is False
    assert points_by_period["2026-02"]["consumption_kwh"] is None
