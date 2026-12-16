# backend/tests/integration/test_m8_4_zero_integrations_regression.py
"""M8-4's own acceptance criterion: 'nenhuma tela do sistema pode assumir que IoT existe... toda
feature de consumo funciona só com dados de fatura' -- proven here directly against the real
dashboard/meters/energy-bills routes for a freshly created organization that has created zero
`integrations` rows and whose one meter's own `integration_id` is NULL, exactly as every
organization already was before this phase existed. This is deliberately its own freshly-created,
uniquely-named organization (per this plan's Conventions note), never the shared demo org, because
every assertion below is an org-wide 'zero'/'empty' count."""
import uuid
from datetime import datetime, timezone
from decimal import Decimal
import pytest
from fakeredis.aioredis import FakeRedis
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from app.auth import dependencies
from app.auth.cookies import COOKIE_NAME, sign_session_id
from app.auth.session import SessionStore
from app.db import AsyncSessionLocal
from app.main import app
from app.models.integration import Integration
from app.models.membership import Membership
from app.models.meter import Meter
from app.models.meter_reading import MeterReading
from app.models.organization import Organization
from app.models.permission import Permission
from app.models.role import Role
from app.models.role_permission import RolePermission
from app.models.site import Site
from app.models.user import User
from app.models.utility_account import UtilityAccount


async def _fresh_org_cookie_with_one_manually_read_meter(monkeypatch) -> dict:
    """Builds exactly the pre-Fase-10 shape every organization already had: a site, a utility
    account, and one submeter fed by a manually-imported reading -- never an integration, never
    a non-null meters.integration_id."""
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"M8-4 Regression Org {suffix}")
        session.add(org)
        await session.flush()

        role = Role(organization_id=org.id, name="m8_4_regression_role", is_system_role=False)
        session.add(role)
        await session.flush()
        for code in ("dashboard.read", "meters.read", "readings.read", "bills.read",
                     "integrations.read"):
            perm = (await session.execute(
                select(Permission).where(Permission.code == code))).scalar_one()
            session.add(RolePermission(role_id=role.id, permission_id=perm.id))

        user = User(email=f"m8-4-regression-{suffix}@test.local")
        session.add(user)
        await session.flush()
        session.add(Membership(organization_id=org.id, user_id=user.id, role_id=role.id,
                                status="active"))

        site = Site(organization_id=org.id, name="M8-4 Site", area_m2=Decimal("500"))
        session.add(site)
        await session.flush()

        utility_account = UtilityAccount(
            organization_id=org.id, site_id=site.id, utility_provider_name="Light",
            account_number=f"UA-{suffix}", commodity="electricity")
        session.add(utility_account)

        meter = Meter(organization_id=org.id, site_id=site.id, serial_number=f"SN-{suffix}",
                       meter_type="submeter", unit="kWh")
        session.add(meter)
        await session.flush()
        # integration_id is never set -- this is the default, pre-Fase-10 shape (M8-4).
        assert meter.integration_id is None

        session.add(MeterReading(
            organization_id=org.id, meter_id=meter.id, ts=datetime.now(timezone.utc),
            value=Decimal("120.000"), unit="kWh", reading_type="interval", quality="good"))

        await session.commit()
        org_id, site_id, meter_id = str(org.id), str(site.id), str(meter.id)
        user_id = str(user.id)

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": user_id, "organization_id": org_id})
    cookie = sign_session_id(session_id)
    return {"cookie": cookie, "org_id": org_id, "site_id": site_id, "meter_id": meter_id}


@pytest.mark.asyncio
async def test_this_organization_has_literally_zero_integrations_rows(monkeypatch):
    ctx = await _fresh_org_cookie_with_one_manually_read_meter(monkeypatch)
    async with AsyncSessionLocal() as session:
        count = (await session.execute(
            select(func.count()).select_from(Integration)
            .where(Integration.organization_id == ctx["org_id"])
        )).scalar_one()
    assert count == 0


@pytest.mark.asyncio
async def test_get_integrations_route_reports_is_empty_for_this_organization(monkeypatch):
    ctx = await _fresh_org_cookie_with_one_manually_read_meter(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/integrations", cookies={COOKIE_NAME: ctx["cookie"]})
    assert resp.status_code == 200
    assert resp.json() == {"is_empty": True, "integrations": []}


@pytest.mark.asyncio
async def test_meters_route_shows_the_manually_read_meter_with_a_null_integration_id(monkeypatch):
    ctx = await _fresh_org_cookie_with_one_manually_read_meter(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/meters", cookies={COOKIE_NAME: ctx["cookie"]})
    assert resp.status_code == 200
    meters = resp.json()
    assert len(meters) == 1
    assert meters[0]["id"] == ctx["meter_id"]
    assert meters[0]["integration_id"] is None


@pytest.mark.asyncio
async def test_meter_readings_route_still_works_with_zero_integrations(monkeypatch):
    ctx = await _fresh_org_cookie_with_one_manually_read_meter(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/meters/{ctx['meter_id']}/readings",
                                 cookies={COOKIE_NAME: ctx["cookie"]})
    assert resp.status_code == 200
    readings = resp.json()
    assert len(readings) == 1
    assert readings[0]["value"] == "120.000"
    assert readings[0]["quality"] == "good"


@pytest.mark.asyncio
async def test_dashboard_consumption_route_does_not_crash_with_zero_integrations(monkeypatch):
    ctx = await _fresh_org_cookie_with_one_manually_read_meter(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/dashboard/consumption?site_id={ctx['site_id']}",
                                 cookies={COOKIE_NAME: ctx["cookie"]})
    assert resp.status_code == 200


@pytest.mark.asyncio
async def test_dashboard_kpis_route_does_not_crash_with_zero_integrations(monkeypatch):
    ctx = await _fresh_org_cookie_with_one_manually_read_meter(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/dashboard/kpis?site_id={ctx['site_id']}",
                                 cookies={COOKIE_NAME: ctx["cookie"]})
    assert resp.status_code == 200
    # Zero audited bills in the default window -- the pre-existing "no data yet" empty-state
    # path, completely unrelated to integrations, must still be the thing that fires.
    assert resp.json()["is_empty"] is True


@pytest.mark.asyncio
async def test_dashboard_portfolio_and_executive_routes_do_not_crash_with_zero_integrations(monkeypatch):
    ctx = await _fresh_org_cookie_with_one_manually_read_meter(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        portfolio_resp = await client.get("/dashboard/portfolio", cookies={COOKIE_NAME: ctx["cookie"]})
        executive_resp = await client.get("/dashboard/executive", cookies={COOKIE_NAME: ctx["cookie"]})
    assert portfolio_resp.status_code == 200
    assert portfolio_resp.json()["is_empty"] is False  # the site itself exists
    assert executive_resp.status_code == 200


@pytest.mark.asyncio
async def test_energy_bills_route_works_with_zero_integrations_and_zero_bills(monkeypatch):
    ctx = await _fresh_org_cookie_with_one_manually_read_meter(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/energy-bills", cookies={COOKIE_NAME: ctx["cookie"]})
    assert resp.status_code == 200
    assert resp.json() == []
