import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_get_notification_preferences_defaults_to_no_muted_severities(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/notification-preferences", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["muted_severities"] == []


@pytest.mark.asyncio
async def test_patch_can_mute_low_without_confirmation(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            "/notification-preferences", json={"muted_severities": ["low"]},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["muted_severities"] == ["low"]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await client.patch("/notification-preferences", json={"muted_severities": []},
                            cookies={COOKIE_NAME: cookie})


@pytest.mark.asyncio
async def test_patch_rejects_muting_critical_without_confirmation(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            "/notification-preferences", json={"muted_severities": ["critical"]},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_patch_allows_muting_critical_with_confirmation(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            "/notification-preferences",
            json={"muted_severities": ["critical"], "confirm_critical_mute": True},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["muted_severities"] == ["critical"]

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await client.patch("/notification-preferences", json={"muted_severities": []},
                            cookies={COOKIE_NAME: cookie})
