import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_benchmarking_groups_sites_by_type_and_excludes_sites_without_occupancy_profile(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        await client.post("/sites", json={
            "name": f"Bench Retail A {suffix}", "area_m2": 100, "type": "retail",
            "occupancy_profile": {"occupants": 10}}, cookies={COOKIE_NAME: cookie})
        await client.post("/sites", json={
            "name": f"Bench Retail B {suffix}", "area_m2": 200, "type": "retail"},
            cookies={COOKIE_NAME: cookie})  # no occupancy_profile -- must be excluded
        resp = await client.get("/benchmarking", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    body = resp.json()
    excluded_names = [e["site_name"] for e in body["excluded"]]
    assert f"Bench Retail B {suffix}" in excluded_names
