import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import tenant_scoped_session
from app.models.notification import Notification
from tests.integration.test_meters_route_create import _admin_cookie
from app.db import AsyncSessionLocal
from sqlalchemy import select
from app.models.user import User
from app.seed import DEMO_USER_EMAIL


@pytest.mark.asyncio
async def test_a_muted_severity_is_excluded_by_default_and_included_with_include_muted(monkeypatch):
    # NOTE: the plan's own pseudocode for this test used severity="low" to match
    # NotificationPreference's mute vocabulary (KNOWN_SEVERITIES = {"low","warning","critical"}
    # in app.analytics.notification_mute), but the notifications table's own
    # ck_notifications_severity check constraint only allows ('info','warning','critical') --
    # there is no migration anywhere in this plan widening it to accept 'low'. Using "warning"
    # here instead, which is valid under both vocabularies, exercises the exact same behavior
    # (a muted severity is excluded by default, included with ?include_muted=true) without
    # inserting a row the real schema would reject.
    cookie, org_id = await _admin_cookie(monkeypatch)

    async with AsyncSessionLocal() as session:
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        admin_id = admin.id

    async for db in tenant_scoped_session(org_id):
        db.add(Notification(
            organization_id=org_id, user_id=admin_id, type="system", severity="warning",
            title="warning severity test", body="b", channel="in_app", status="sent"))
        await db.commit()

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.patch("/notification-preferences", json={"muted_severities": ["warning"]},
                                cookies={COOKIE_NAME: cookie})
            default_resp = await client.get("/notifications", cookies={COOKIE_NAME: cookie})
            included_resp = await client.get("/notifications?include_muted=true",
                                              cookies={COOKIE_NAME: cookie})

        default_titles = [n["title"] for n in default_resp.json()["notifications"]]
        included_titles = [n["title"] for n in included_resp.json()["notifications"]]
        assert "warning severity test" not in default_titles
        assert "warning severity test" in included_titles
    finally:
        # Cleanup: _admin_cookie reuses the shared demo org/user -- restore its preference so
        # other tests relying on the default (nothing muted) are unaffected.
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            await client.patch("/notification-preferences", json={"muted_severities": []},
                                cookies={COOKIE_NAME: cookie})
