"""M8-2's own acceptance criterion ('teste de conexão antes de ativar') is enforced here, not
merely by UI convention: activate always calls health_check() itself, right now -- it never reads
a separately-cached result from a prior POST .../test-connection call, so a config edited between
the two calls can never be activated on stale evidence."""
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.integrations.base import ConnectorError, ConnectorHealth
from tests.integration.test_meters_route_create import _admin_cookie
import app.api.routes_integrations as routes_integrations


class _FakeConnector:
    def __init__(self, health=None, raises=None):
        self._health = health
        self._raises = raises

    async def health_check(self):
        if self._raises is not None:
            raise self._raises
        return self._health

    async def fetch_readings(self):
        return []


async def _create_integration(client, cookie) -> str:
    resp = await client.post(
        "/integrations", json={"type": "mqtt", "name": "Gateway Ativação"},
        cookies={COOKIE_NAME: cookie})
    return resp.json()["id"]


@pytest.mark.asyncio
async def test_activate_flips_status_to_active_when_health_check_passes_right_now(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    monkeypatch.setattr(routes_integrations, "connector_factory",
                         lambda integration: _FakeConnector(health=ConnectorHealth(status="healthy")))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        integration_id = await _create_integration(client, cookie)
        resp = await client.patch(f"/integrations/{integration_id}/activate",
                                   cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["status"] == "active"


@pytest.mark.asyncio
async def test_activate_rejects_with_409_and_a_specific_never_generic_message_on_failure(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    monkeypatch.setattr(
        routes_integrations, "connector_factory",
        lambda integration: _FakeConnector(
            raises=ConnectorError("invalid_credential", "credential_ref não resolve a uma credencial válida")))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        integration_id = await _create_integration(client, cookie)
        resp = await client.patch(f"/integrations/{integration_id}/activate",
                                   cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
    detail = resp.json()["detail"]
    assert "invalid_credential" in detail
    assert "credential_ref não resolve a uma credencial válida" in detail


@pytest.mark.asyncio
async def test_activate_on_failure_sets_status_error_never_leaves_it_silently_inactive(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    monkeypatch.setattr(
        routes_integrations, "connector_factory",
        lambda integration: _FakeConnector(raises=ConnectorError("timeout", "sem resposta em 5s")))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        integration_id = await _create_integration(client, cookie)
        await client.patch(f"/integrations/{integration_id}/activate", cookies={COOKIE_NAME: cookie})
        detail_resp = await client.get(f"/integrations/{integration_id}", cookies={COOKIE_NAME: cookie})
    assert detail_resp.json()["status"] == "error"


@pytest.mark.asyncio
async def test_activate_404s_for_an_unknown_integration(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            "/integrations/99999999-9999-9999-9999-999999999999/activate",
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
