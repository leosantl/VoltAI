import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.organization import Organization
from app.models.user import User
from app.models.membership import Membership
from app.seed import seed_all, DEMO_USER_EMAIL


@pytest.mark.asyncio
async def test_seed_all_creates_demo_org_user_and_membership():
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        org = (await session.execute(
            select(Organization).where(Organization.name == "VoltAI Demo Org")
        )).scalar_one()
        user = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.organization_id == org.id, Membership.user_id == user.id)
        )).scalar_one()
        assert membership.status == "active"
