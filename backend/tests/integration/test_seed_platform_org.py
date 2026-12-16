import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.role import Role
from app.models.user import User
from app.seed import PLATFORM_ADMIN_EMAIL, seed_all


@pytest.mark.asyncio
async def test_seed_creates_a_dedicated_platform_organization():
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        org = (await session.execute(
            select(Organization).where(Organization.is_platform.is_(True)))).scalar_one()
        assert org.name == "VoltAI Platform"


@pytest.mark.asyncio
async def test_seed_creates_a_platform_admin_membership_in_the_platform_org():
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        org = (await session.execute(
            select(Organization).where(Organization.is_platform.is_(True)))).scalar_one()
        user = (await session.execute(
            select(User).where(User.email == PLATFORM_ADMIN_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.organization_id == org.id,
                                      Membership.user_id == user.id))).scalar_one()
        role = (await session.execute(select(Role).where(Role.id == membership.role_id))).scalar_one()
        assert role.name == "platform_admin"
        assert membership.status == "active"
