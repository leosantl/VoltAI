import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from app.api.routes_feature_flags import router as feature_flags_router
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_meters_route_create import _admin_cookie

# NOTE: this test builds its own minimal FastAPI app (rather than importing `app.main.app`)
# because `app/main.py` is being wired centrally once every parallel front's new router lands
# (see Task 49) -- not here. `require_feature_enabled`/`get_current_session` resolve to the
# exact same module-level callables either way, so this exercises the real route unchanged.
test_app = FastAPI()
test_app.include_router(feature_flags_router)


@pytest.mark.asyncio
async def test_feature_flags_me_defaults_every_module_to_enabled(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
        resp = await client.get("/feature-flags/me", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    flags = resp.json()["flags"]
    assert flags["m8_iot_integration_hub"] is True
    assert len(flags) == 10


@pytest.mark.asyncio
async def test_feature_flags_me_reflects_a_disabled_module(monkeypatch):
    from sqlalchemy import text
    cookie, org_id = await _admin_cookie(monkeypatch)
    async for db in tenant_scoped_session(org_id):
        await db.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key, enabled) "
            "VALUES (:o, 'm9_notification_center', false) "
            "ON CONFLICT (organization_id, module_key) DO UPDATE SET enabled = false"),
            {"o": org_id})
        await db.commit()

    try:
        async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
            resp = await client.get("/feature-flags/me", cookies={COOKIE_NAME: cookie})
        assert resp.json()["flags"]["m9_notification_center"] is False
    finally:
        # Cleanup: _admin_cookie reuses the shared demo organization, so leave it as found.
        async for db in tenant_scoped_session(org_id):
            await db.execute(text(
                "DELETE FROM feature_flags WHERE organization_id = :o AND module_key = "
                "'m9_notification_center'"), {"o": org_id})
            await db.commit()
