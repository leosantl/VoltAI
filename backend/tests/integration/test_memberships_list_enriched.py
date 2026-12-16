import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_list_memberships_includes_user_email_and_role_name(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/memberships", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    rows = resp.json()
    admin_row = next(r for r in rows if r["role_name"] == "org_admin")
    assert "@" in admin_row["user_email"]
    assert admin_row["status"] == "active"
