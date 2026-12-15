import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
import app.db as db_module
from tests.integration.test_forecasts_list_route import _admin_cookie


@pytest.mark.asyncio
async def test_get_forecasts_uses_get_db_for_session_not_plain_get_db(monkeypatch):
    calls = {"tenant_scoped": 0, "plain": 0}
    original_tenant_scoped = db_module.get_db_for_session
    original_plain = db_module.get_db

    async def spy_tenant_scoped(*args, **kwargs):
        calls["tenant_scoped"] += 1
        async for s in original_tenant_scoped(*args, **kwargs):
            yield s

    async def spy_plain(*args, **kwargs):
        calls["plain"] += 1
        async for s in original_plain(*args, **kwargs):
            yield s

    monkeypatch.setattr(db_module, "get_db_for_session", spy_tenant_scoped)
    monkeypatch.setattr(db_module, "get_db", spy_plain)

    cookie, _ = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/forecasts", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert calls["plain"] == 0, "GET /forecasts must never use the plain (non-RLS) get_db"
