import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_get_integration_by_id_returns_the_full_record(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/integrations", json={"type": "modbus_tcp", "name": "Gateway Detalhe"},
            cookies={COOKIE_NAME: cookie})
        resp = await client.get(f"/integrations/{created.json()['id']}", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert resp.json()["name"] == "Gateway Detalhe"


@pytest.mark.asyncio
async def test_get_integration_by_id_404s_for_an_unknown_id(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            "/integrations/99999999-9999-9999-9999-999999999999", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
