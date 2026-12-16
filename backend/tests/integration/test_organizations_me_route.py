import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_get_organizations_me_returns_current_org_settings(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/organizations/me", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["id"] == org_id
    assert "timezone" in resp.json()
    assert resp.json()["retention_policy"] == {}


@pytest.mark.asyncio
async def test_patch_organizations_me_updates_timezone_and_retention_policy(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            resp = await client.patch(
                "/organizations/me",
                json={"timezone": "America/Recife", "retention_policy": {"months": 36}},
                cookies={COOKIE_NAME: cookie})
        assert resp.status_code == 200
        assert resp.json()["timezone"] == "America/Recife"
        assert resp.json()["retention_policy"] == {"months": 36}
    finally:
        # Cleanup: _admin_cookie reuses the shared demo organization seeded by app.seed.seed_all,
        # so leaving timezone/retention_policy mutated here would leak into every other test that
        # asserts the pristine defaults for it (e.g. test_get_organizations_me_returns_current_org_
        # settings). Restore the model's own server defaults explicitly, even if an assertion
        # above fails, rather than relying on test ordering.
        from app.db import AsyncSessionLocal
        from sqlalchemy import text
        async with AsyncSessionLocal() as db:
            await db.execute(text(
                "UPDATE organizations SET timezone = 'America/Sao_Paulo', "
                "retention_policy = '{}'::jsonb WHERE id = :o"), {"o": org_id})
            await db.commit()
