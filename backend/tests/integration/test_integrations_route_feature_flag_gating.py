import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_disabling_m8_blocks_list_and_create_integrations_endpoints(monkeypatch):
    from sqlalchemy import text
    cookie, org_id = await _admin_cookie(monkeypatch)

    async for db in tenant_scoped_session(org_id):
        await db.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key, enabled) "
            "VALUES (:o, 'm8_iot_integration_hub', false) "
            "ON CONFLICT (organization_id, module_key) DO UPDATE SET enabled = false"),
            {"o": org_id})
        await db.commit()

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            list_resp = await client.get("/integrations", cookies={COOKIE_NAME: cookie})
            create_resp = await client.post(
                "/integrations", json={"type": "modbus_tcp", "name": "Gateway"},
                cookies={COOKIE_NAME: cookie})

        assert list_resp.status_code == 403
        assert create_resp.status_code == 403
    finally:
        # Cleanup: _admin_cookie reuses the shared demo organization seeded by app.seed.seed_all,
        # so leaving this flag disabled would leak into every other test/suite run against it --
        # restore the fail-open default explicitly rather than relying on test ordering. This runs
        # even if an assertion above fails, so a broken test never permanently disables the demo
        # org's m8_iot_integration_hub flag for every other test that reuses it.
        async for db in tenant_scoped_session(org_id):
            await db.execute(text(
                "DELETE FROM feature_flags WHERE organization_id = :o AND module_key = "
                "'m8_iot_integration_hub'"), {"o": org_id})
            await db.commit()


@pytest.mark.asyncio
async def test_integrations_endpoints_work_normally_with_no_flag_row(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/integrations", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
