import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_baselines_route_cross_org_isolation import _second_org_admin_cookie
from tests.integration.test_savings_measurements_create_route import (
    _insert_completed_plan_with_baseline,
)


@pytest.mark.asyncio
async def test_cross_org_requests_against_another_orgs_measurements_all_404(monkeypatch):
    cookie, org_a_id = await _admin_cookie(monkeypatch)
    plan_id, _, _ = await _insert_completed_plan_with_baseline(org_a_id)
    other_org_cookie = await _second_org_admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        create_resp = await client.post(f"/action-plans/{plan_id}/savings-measurements", json={},
                                         cookies={COOKIE_NAME: other_org_cookie})
        list_resp = await client.get(f"/action-plans/{plan_id}/savings-measurements",
                                      cookies={COOKIE_NAME: other_org_cookie})
        measurement_resp = await client.get(f"/action-plans/{plan_id}/measurement",
                                             cookies={COOKIE_NAME: other_org_cookie})

    assert create_resp.status_code == 404
    assert list_resp.status_code == 404
    assert measurement_resp.status_code == 404
