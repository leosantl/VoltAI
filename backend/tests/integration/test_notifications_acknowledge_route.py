import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import AsyncSessionLocal
from app.models.user import User
from app.seed import DEMO_USER_EMAIL
from tests.integration.test_notifications_list_route import _admin_cookie, _insert_notification


@pytest.mark.asyncio
async def test_acknowledge_sets_status_and_timestamp(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncSessionLocal() as session:
        admin_user_id = str((await session.execute(
            select(User.id).where(User.email == DEMO_USER_EMAIL))).scalar_one())
    notif_id = await _insert_notification(org_id, admin_user_id, status="sent")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/notifications/{notif_id}/acknowledge",
                                  cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "acknowledged"
    assert body["acknowledged_at"] is not None


@pytest.mark.asyncio
async def test_acknowledge_404s_for_a_notification_addressed_to_someone_else(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    # Insert directly, bypassing the FK, is not possible -- instead insert for a real other user.
    async with AsyncSessionLocal() as session:
        other = User(email=f"someone-else-{uuid.uuid4()}@test.local")
        session.add(other)
        await session.flush()
        other_user_id = str(other.id)
        await session.commit()
    notif_id = await _insert_notification(org_id, other_user_id, status="sent")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/notifications/{notif_id}/acknowledge",
                                  cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
