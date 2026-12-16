"""The four CONNECTOR_ERROR_CODES (Task 9) must each surface here, verbatim, never collapsed
into one generic 'connection failed' message -- Jornada 6 step 2 / M8-2's own acceptance
criterion. app.api.routes_integrations.connector_factory is a module-level function looked up by
name at call time (never bound at route-decoration time, unlike Depends()), so monkeypatching it
directly on the module *does* redirect every route that calls it -- this is a real, non-vacuous
test seam, not the Depends()-vacuity pattern the RLS-wiring regression test documents."""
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
        "/integrations", json={"type": "modbus_tcp", "name": "Gateway Teste Conexão"},
        cookies={COOKIE_NAME: cookie})
    return resp.json()["id"]


@pytest.mark.asyncio
async def test_test_connection_reports_healthy_with_no_error_code(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    monkeypatch.setattr(routes_integrations, "connector_factory",
                         lambda integration: _FakeConnector(health=ConnectorHealth(status="healthy")))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        integration_id = await _create_integration(client, cookie)
        resp = await client.post(f"/integrations/{integration_id}/test-connection",
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json() == {"status": "healthy", "error_code": None, "message": ""}


@pytest.mark.parametrize("code,message", [
    ("timeout", "sem resposta do gateway em 5s"),
    ("auth", "credenciais de autenticação MQTT rejeitadas pelo broker"),
    ("protocol_incompatible", "versão do protocolo Modbus não suportada pelo dispositivo"),
    ("invalid_credential", "credential_ref não resolve a uma credencial válida"),
])
@pytest.mark.asyncio
async def test_test_connection_reports_each_specific_error_code_never_generic(
    monkeypatch, code, message,
):
    cookie, _ = await _admin_cookie(monkeypatch)
    monkeypatch.setattr(routes_integrations, "connector_factory",
                         lambda integration: _FakeConnector(raises=ConnectorError(code, message)))
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        integration_id = await _create_integration(client, cookie)
        resp = await client.post(f"/integrations/{integration_id}/test-connection",
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "down"
    assert body["error_code"] == code
    assert body["message"] == message


@pytest.mark.asyncio
async def test_test_connection_404s_for_an_unknown_integration(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/integrations/99999999-9999-9999-9999-999999999999/test-connection",
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
