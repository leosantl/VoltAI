import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
import app.db as db_module
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_baselines_create_route import _insert_plan_without_baseline
from tests.integration.test_savings_measurements_create_route import (
    _insert_completed_plan_with_baseline,
)


@pytest.mark.asyncio
async def test_get_baselines_uses_get_db_for_session_not_plain_get_db(monkeypatch):
    calls = {"plain": 0}
    original_plain = db_module.get_db

    async def spy_plain(*args, **kwargs):
        calls["plain"] += 1
        async for s in original_plain(*args, **kwargs):
            yield s

    monkeypatch.setattr(db_module, "get_db", spy_plain)
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _ = await _insert_plan_without_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/action-plans/{plan_id}/baselines", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert calls["plain"] == 0


@pytest.mark.asyncio
async def test_get_measurement_uses_get_db_for_session_not_plain_get_db(monkeypatch):
    calls = {"plain": 0}
    original_plain = db_module.get_db

    async def spy_plain(*args, **kwargs):
        calls["plain"] += 1
        async for s in original_plain(*args, **kwargs):
            yield s

    monkeypatch.setattr(db_module, "get_db", spy_plain)
    cookie, org_id = await _admin_cookie(monkeypatch)
    plan_id, _, _ = await _insert_completed_plan_with_baseline(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/action-plans/{plan_id}/measurement", cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    assert calls["plain"] == 0
