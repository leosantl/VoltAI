import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
import app.db as db_module
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie


@pytest.mark.asyncio
async def test_get_recommendations_uses_get_db_for_session_not_plain_get_db(monkeypatch):
    calls = {"plain": 0}
    original_plain = db_module.get_db

    async def spy_plain(*args, **kwargs):
        calls["plain"] += 1
        async for s in original_plain(*args, **kwargs):
            yield s

    monkeypatch.setattr(db_module, "get_db", spy_plain)
    cookie, _ = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/recommendations", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert calls["plain"] == 0, "GET /recommendations must never use the plain (non-RLS) get_db"
