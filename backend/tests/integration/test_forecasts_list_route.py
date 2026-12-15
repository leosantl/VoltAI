import uuid
import pytest
from datetime import date
from decimal import Decimal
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
from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission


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


async def _insert_forecast(org_id: str, **overrides) -> str:
    # NOTE: deviation from the plan's literal fixture, which used ISO date strings and numeric
    # strings as raw-SQL params. Per this project's documented asyncpg param-typing bug
    # (backend/tests/TENANCY_ISOLATION_CHECKLIST.md and this phase's conventions), real
    # date(...)/Decimal(...) Python objects are used instead.
    defaults = {
        "metric": "consumption", "horizon": "monthly", "period_start": date(2026, 1, 1),
        "period_end": date(2026, 1, 31), "predicted_value": Decimal("1000.000"),
        "confidence_low": Decimal("900.000"), "confidence_high": Decimal("1100.000"),
        "methodology_version": "linear_seasonal.v1", "scenario_id": None,
    }
    defaults.update(overrides)
    async for session in tenant_scoped_session(org_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES "
            "(:o, 'Forecast List Site', 100) RETURNING id"), {"o": org_id})).scalar()
        forecast_id = (await session.execute(text(
            "INSERT INTO forecasts (organization_id, site_id, metric, horizon, period_start, "
            "period_end, predicted_value, confidence_low, confidence_high, methodology_version, "
            "scenario_id) VALUES (:o, :s, :metric, :horizon, :period_start, :period_end, "
            ":predicted_value, :confidence_low, :confidence_high, :methodology_version, "
            ":scenario_id) RETURNING id"), {"o": org_id, "s": site_id, **defaults})).scalar()
        await session.commit()
    return str(forecast_id)


@pytest.mark.asyncio
async def test_list_forecasts_returns_a_just_inserted_base_forecast(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    forecast_id = await _insert_forecast(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/forecasts", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["is_empty"] is False
    ids = {f["id"] for f in body["forecasts"]}
    assert forecast_id in ids  # scoped to this specific inserted row, not an org-wide count


@pytest.mark.asyncio
async def test_list_forecasts_never_returns_a_null_confidence_bound(monkeypatch):
    # M4-1's hard acceptance criterion, asserted again at the HTTP response layer (the DB-level
    # NOT NULL/CHECK constraints from migration 0037 are what actually makes this impossible to
    # violate; this test is the defense-in-depth proof at the boundary the UI actually consumes).
    cookie, org_id = await _admin_cookie(monkeypatch)
    forecast_id = await _insert_forecast(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/forecasts", cookies={COOKIE_NAME: cookie})

    matching = [f for f in resp.json()["forecasts"] if f["id"] == forecast_id][0]
    assert matching["confidence_low"] is not None
    assert matching["confidence_high"] is not None


@pytest.mark.asyncio
async def test_list_forecasts_filters_by_metric_and_horizon(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    consumption_id = await _insert_forecast(org_id, metric="consumption")
    cost_id = await _insert_forecast(org_id, metric="cost")
    annual_id = await _insert_forecast(org_id, metric="consumption", horizon="annual",
                                        period_start=date(2026, 1, 1), period_end=date(2026, 12, 31))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        by_metric = await client.get("/forecasts?metric=cost", cookies={COOKIE_NAME: cookie})
        by_horizon = await client.get("/forecasts?horizon=annual", cookies={COOKIE_NAME: cookie})

    metric_ids = {f["id"] for f in by_metric.json()["forecasts"]}
    assert cost_id in metric_ids and consumption_id not in metric_ids

    horizon_ids = {f["id"] for f in by_horizon.json()["forecasts"]}
    assert annual_id in horizon_ids and consumption_id not in horizon_ids


@pytest.mark.asyncio
async def test_list_forecasts_without_scenario_id_returns_only_base_rows(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    base_id = await _insert_forecast(org_id)
    scenario_id = str(uuid.uuid4())
    scenario_row_id = await _insert_forecast(
        org_id, scenario_id=scenario_id, methodology_version="night_consumption_reduction.v1")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        default_resp = await client.get("/forecasts", cookies={COOKIE_NAME: cookie})
        scenario_resp = await client.get(
            f"/forecasts?scenario_id={scenario_id}", cookies={COOKIE_NAME: cookie})

    default_ids = {f["id"] for f in default_resp.json()["forecasts"]}
    assert base_id in default_ids and scenario_row_id not in default_ids

    scenario_ids = {f["id"] for f in scenario_resp.json()["forecasts"]}
    assert scenario_row_id in scenario_ids and base_id not in scenario_ids


@pytest.mark.asyncio
async def test_list_forecasts_is_empty_for_a_fresh_organization_with_zero_forecasts(monkeypatch):
    # Deliberately NOT the shared demo org (see this plan's conventions note) — an is_empty
    # assertion must never depend on no other test having touched the shared org first.
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Forecasts Empty Org {suffix}")
        session.add(org)
        await session.flush()
        role = Role(organization_id=org.id, name="forecasts_empty_role", is_system_role=False)
        session.add(role)
        await session.flush()
        forecasts_read = (await session.execute(
            select(Permission).where(Permission.code == "forecasts.read"))).scalar_one()
        session.add(RolePermission(role_id=role.id, permission_id=forecasts_read.id))
        user = User(email=f"forecasts-empty-{suffix}@test.local")
        session.add(user)
        await session.flush()
        session.add(Membership(organization_id=org.id, user_id=user.id, role_id=role.id,
                                status="active"))
        await session.commit()
        org_id, user_id = str(org.id), str(user.id)

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": user_id, "organization_id": org_id})
    cookie = sign_session_id(session_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/forecasts", cookies={COOKIE_NAME: cookie})

    assert resp.json() == {"is_empty": True, "forecasts": []}
