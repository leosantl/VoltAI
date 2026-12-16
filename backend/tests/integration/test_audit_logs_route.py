import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_audit_logs_lists_entries_for_the_callers_own_organization(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/sites", json={"name": f"Audit Route Site {suffix}", "area_m2": 10},
                           cookies={COOKIE_NAME: cookie})
        resp = await client.get("/audit-logs?entity_type=sites", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    rows = resp.json()["audit_logs"]
    assert any(r["entity_type"] == "sites" and r["action"] == "create" for r in rows)


@pytest.mark.asyncio
async def test_audit_logs_never_shows_platform_level_null_org_rows(monkeypatch):
    # audit_logs.organization_id IS NULL for platform-level actions (data-model.md); the route's
    # own WHERE organization_id = <caller's org> clause naturally excludes NULL rows -- no
    # special-casing needed, but asserted explicitly here as a regression guard.
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/audit-logs", cookies={COOKIE_NAME: cookie})
    assert all(r["organization_id"] is not None for r in resp.json()["audit_logs"])


@pytest.mark.asyncio
async def test_audit_logs_filters_by_period(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            "/audit-logs?start=2099-01-01&end=2099-12-31", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["audit_logs"] == []  # nothing happened in the year 2099 yet
