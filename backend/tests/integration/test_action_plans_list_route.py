from datetime import date
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from app.models.user import User
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_recommendations_list_route import _insert_recommendation


async def _insert_action_plan(org_id: str, **overrides) -> str:
    async for session in tenant_scoped_session(org_id):
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        await session.commit()
    reco_id = await _insert_recommendation(org_id, status="approved")
    defaults = {"title": "Plano", "owner_user_id": str(admin_user_id), "due_date": date(2027, 1, 1),
                "status": "planned"}
    defaults.update(overrides)
    async for session in tenant_scoped_session(org_id):
        plan_id = (await session.execute(text(
            "INSERT INTO action_plans (organization_id, recommendation_id, title, "
            "owner_user_id, due_date, status) VALUES "
            "(:o, :r, :title, :owner_user_id, :due_date, :status) RETURNING id"),
            {"o": org_id, "r": reco_id, **defaults})).scalar()
        await session.commit()
    return str(plan_id)


@pytest.mark.asyncio
async def test_list_action_plans_filters_by_status(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    planned_id = await _insert_action_plan(org_id, status="planned")
    completed_id = await _insert_action_plan(org_id, status="completed")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/action-plans?status=completed", cookies={COOKIE_NAME: cookie})

    ids = {p["id"] for p in resp.json()["action_plans"]}
    assert completed_id in ids and planned_id not in ids


@pytest.mark.asyncio
async def test_list_action_plans_exposes_has_intervention_comparison_flag(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    completed_id = await _insert_action_plan(org_id, status="completed")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/action-plans", cookies={COOKIE_NAME: cookie})

    by_id = {p["id"]: p for p in resp.json()["action_plans"]}
    assert by_id[completed_id]["has_intervention_comparison"] is True
