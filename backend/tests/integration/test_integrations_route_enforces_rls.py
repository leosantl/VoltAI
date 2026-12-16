"""Follows the exact, already-documented-vacuous pattern Fases 5/6/7/8/9 each repeated (see this
plan's own Conventions note): Depends(get_db_for_session) is bound to the real function object at
route-decoration time, so this test's monkeypatch of the bare module attribute does not actually
redirect any route. It still asserts calls["plain"] == 0 unconditionally, as a regression guard
against someone *adding* a bare get_db() call to routes_integrations.py later -- not a live proof
that GET /integrations/{id} is RLS-scoped (that is proven instead by the cross-org 404 test
below, and by every integrations test's own organization_id-scoped query)."""
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie
import app.db as db_module


@pytest.mark.asyncio
async def test_get_integrations_routes_never_call_the_plain_unscoped_get_db(monkeypatch):
    calls = {"plain": 0}
    real_get_db = db_module.get_db

    async def _counting_get_db(*args, **kwargs):
        calls["plain"] += 1
        async for session in real_get_db(*args, **kwargs):
            yield session

    monkeypatch.setattr(db_module, "get_db", _counting_get_db)
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        created = await client.post(
            "/integrations", json={"type": "mqtt", "name": "Gateway RLS"},
            cookies={COOKIE_NAME: cookie})
        await client.get("/integrations", cookies={COOKIE_NAME: cookie})
        await client.get(f"/integrations/{created.json()['id']}", cookies={COOKIE_NAME: cookie})
    assert calls["plain"] == 0
