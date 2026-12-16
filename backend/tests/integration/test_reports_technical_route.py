import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie
from tests.integration.test_reports_executive_route import _admin_cookie_for_a_brand_new_org


@pytest.mark.asyncio
async def test_technical_report_with_no_anomalies_or_audit_rows_is_empty(monkeypatch):
    # A brand-new organization, never touched by any other test -- the shared demo org used
    # elsewhere in this suite accumulates audit_logs rows from every other test that writes to
    # it, so it can never be asserted empty (see test_reports_executive_route.py's own helper
    # for why).
    cookie, _ = await _admin_cookie_for_a_brand_new_org(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/reports/technical", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["lines"] == []


@pytest.mark.asyncio
async def test_technical_report_includes_an_audit_line_for_a_recent_write(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/sites", json={"name": f"Tech Report Site {suffix}", "area_m2": 10},
                           cookies={COOKIE_NAME: cookie})
        resp = await client.get("/reports/technical", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert any(l["source_table"] == "audit_logs" for l in resp.json()["lines"])
