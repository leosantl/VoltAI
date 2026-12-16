import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import AsyncSessionLocal
from app.models.membership import Membership
from app.models.role import Role
from app.models.user import User
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_patch_memberships_deactivates_a_user(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        role = (await session.execute(
            select_role := __import__("sqlalchemy").select(Role).where(
                Role.name == "facility_manager", Role.organization_id.is_(None)))
        ).scalar_one()
        user = User(email=f"patch-membership-{suffix}@test.local")
        session.add(user)
        await session.flush()
        membership = Membership(organization_id=uuid.UUID(org_id), user_id=user.id,
                                  role_id=role.id, status="active")
        session.add(membership)
        await session.commit()
        membership_id = membership.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            f"/memberships/{membership_id}", json={"status": "removed"},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["status"] == "removed"


@pytest.mark.asyncio
async def test_patch_memberships_changes_role(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    from sqlalchemy import select as sa_select
    async with AsyncSessionLocal() as session:
        old_role = (await session.execute(
            sa_select(Role).where(Role.name == "facility_manager", Role.organization_id.is_(None))
        )).scalar_one()
        new_role = (await session.execute(
            sa_select(Role).where(Role.name == "auditor", Role.organization_id.is_(None))
        )).scalar_one()
        user = User(email=f"patch-role-{suffix}@test.local")
        session.add(user)
        await session.flush()
        membership = Membership(organization_id=uuid.UUID(org_id), user_id=user.id,
                                  role_id=old_role.id, status="active")
        session.add(membership)
        await session.commit()
        membership_id, new_role_id = membership.id, new_role.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            f"/memberships/{membership_id}", json={"role_id": str(new_role_id)},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["role_id"] == str(new_role_id)


@pytest.mark.asyncio
async def test_patch_memberships_from_another_org_is_rejected_with_404(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    from app.models.organization import Organization
    suffix = uuid.uuid4()
    from sqlalchemy import select as sa_select
    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Membership Patch Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        role = (await session.execute(
            sa_select(Role).where(Role.name == "auditor", Role.organization_id.is_(None))
        )).scalar_one()
        user_b = User(email=f"patch-membership-isob-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        membership_b = Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role.id,
                                    status="active")
        session.add(membership_b)
        await session.commit()
        membership_b_id = membership_b.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.patch(
            f"/memberships/{membership_b_id}", json={"status": "removed"},
            cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
