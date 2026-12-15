import uuid
from datetime import date, timedelta
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from app.models.user import User
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_recommendations_list_route import _insert_recommendation


@pytest.mark.asyncio
async def test_create_action_plan_requires_an_approved_recommendation(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="proposed")  # not yet approved

    async for session in tenant_scoped_session(org_id):
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        await session.commit()

    due_date = (date.today() + timedelta(days=30)).isoformat()
    payload = {"recommendation_id": reco_id, "title": "Plano",
               "owner_user_id": str(admin_user_id), "due_date": due_date}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/action-plans", json=payload, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_create_action_plan_succeeds_for_an_approved_recommendation_and_bumps_its_status(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")
    async for session in tenant_scoped_session(org_id):
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        await session.commit()

    due_date = (date.today() + timedelta(days=30)).isoformat()
    payload = {"recommendation_id": reco_id, "title": "Trocar lampadas",
               "owner_user_id": str(admin_user_id), "due_date": due_date}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/action-plans", json=payload, cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "planned"
    assert body["recommendation_id"] == reco_id

    async for session in tenant_scoped_session(org_id):
        row = (await session.execute(text(
            "SELECT status FROM recommendations WHERE id = :r"), {"r": reco_id})).one()
    assert row.status == "in_progress"


@pytest.mark.asyncio
async def test_create_action_plan_rejects_a_past_due_date(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    reco_id = await _insert_recommendation(org_id, status="approved")
    async for session in tenant_scoped_session(org_id):
        admin_user_id = (await session.execute(select(User.id).limit(1))).scalar_one()
        await session.commit()

    past_due = (date.today() - timedelta(days=1)).isoformat()
    payload = {"recommendation_id": reco_id, "title": "Plano", "owner_user_id": str(admin_user_id),
               "due_date": past_due}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post("/action-plans", json=payload, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422
