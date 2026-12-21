import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.membership import Membership
from app.models.organization import Organization
from app.models.user import User
from app.seed import E2E_USER_EMAIL, seed_all


@pytest.mark.asyncio
async def test_seed_creates_a_dedicated_e2e_org_with_an_active_org_admin_membership():
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        org = (await session.execute(
            select(Organization).where(Organization.name == "VoltAI E2E Org"))).scalar_one()
        user = (await session.execute(
            select(User).where(User.email == E2E_USER_EMAIL))).scalar_one()
        membership = (await session.execute(select(Membership).where(
            Membership.organization_id == org.id, Membership.user_id == user.id
        ))).scalar_one()
        assert membership.status == "active"


@pytest.mark.asyncio
async def test_seed_is_idempotent_for_the_e2e_org():
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await seed_all(session)
        await session.commit()
        orgs = (await session.execute(
            select(Organization).where(Organization.name == "VoltAI E2E Org"))).scalars().all()
        assert len(orgs) == 1
