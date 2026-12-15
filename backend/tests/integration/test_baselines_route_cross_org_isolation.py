import uuid
import pytest
from fakeredis.aioredis import FakeRedis
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.main import app
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.role import Role
from app.models.user import User
from tests.integration.test_recommendations_create_from_anomaly_route import _admin_cookie
from tests.integration.test_baselines_create_route import _insert_plan_without_baseline


async def _second_org_admin_cookie(monkeypatch) -> str:
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Baseline Cross-Org {suffix}")
        session.add(org)
        await session.flush()
        role = (await session.execute(
            select(Role).where(Role.name == "org_admin", Role.organization_id.is_(None))
        )).scalar_one()
        user = User(email=f"baseline-cross-{suffix}@test.local")
        session.add(user)
        await session.flush()
        session.add(Membership(organization_id=org.id, user_id=user.id, role_id=role.id,
                                status="active"))
        await session.commit()
        org_id, user_id = str(org.id), str(user.id)

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create({"user_id": user_id, "organization_id": org_id})
    return sign_session_id(session_id)


@pytest.mark.asyncio
async def test_cross_org_requests_against_another_orgs_plan_all_404(monkeypatch):
    _, org_a_id = await _admin_cookie(monkeypatch)
    plan_id, _ = await _insert_plan_without_baseline(org_a_id)
    other_org_cookie = await _second_org_admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        list_resp = await client.get(f"/action-plans/{plan_id}/baselines",
                                      cookies={COOKIE_NAME: other_org_cookie})
        create_resp = await client.post(f"/action-plans/{plan_id}/baselines",
                                         cookies={COOKIE_NAME: other_org_cookie})

    assert list_resp.status_code == 404
    assert create_resp.status_code == 404
