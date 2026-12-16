import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_platform_organizations_route import _platform_admin_cookie
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_platform_admin_can_disable_a_module_for_any_organization(monkeypatch):
    # `_admin_cookie` must run first: both helpers monkeypatch `dependencies.get_redis` with a
    # brand new FakeRedis instance each (they don't share state across separate FakeRedis()
    # instances -- confirmed empirically, not just assumed), so whichever helper runs LAST wins
    # for every request made afterwards. Only `platform_cookie`'s session actually needs to
    # resolve below (both requests authenticate as the platform admin); `target_org_id` is only
    # ever used as a plain value in the request bodies, never to authenticate as that org.
    _, target_org_id = await _admin_cookie(monkeypatch)
    platform_cookie = await _platform_admin_cookie(monkeypatch)

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            patch_resp = await client.patch(
                "/platform/feature-flags",
                json={"organization_id": target_org_id, "module_key": "m8_iot_integration_hub",
                      "enabled": False},
                cookies={COOKIE_NAME: platform_cookie})
            get_resp = await client.get(
                f"/platform/feature-flags?organization_id={target_org_id}",
                cookies={COOKIE_NAME: platform_cookie})
        assert patch_resp.status_code == 200
        flags = {f["module_key"]: f["enabled"] for f in get_resp.json()["flags"]}
        assert flags["m8_iot_integration_hub"] is False
    finally:
        # Cleanup: `_admin_cookie` reuses the shared demo organization seeded by
        # app.seed.seed_all, so leaving this flag disabled would leak into every other test/suite
        # run that reuses it (e.g. the Fase 10 /integrations route tests, which assume the
        # default fail-open "enabled"). Restore it explicitly, even if an assertion above fails.
        from app.db import AsyncSessionLocal
        from sqlalchemy import text
        async with AsyncSessionLocal() as db:
            await db.execute(text(
                "DELETE FROM feature_flags WHERE organization_id = :o AND module_key = "
                "'m8_iot_integration_hub'"), {"o": target_org_id})
            await db.commit()


@pytest.mark.asyncio
async def test_a_client_org_admin_cannot_toggle_feature_flags(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            "/platform/feature-flags",
            json={"organization_id": org_id, "module_key": "m8_iot_integration_hub",
                  "enabled": False},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 403
