import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership
from app.auth.permissions import load_permission_codes


@pytest.mark.asyncio
async def test_org_admin_has_users_manage_permission():
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        user = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == user.id)
        )).scalar_one()
        codes = await load_permission_codes(session, user.id, membership.organization_id)
        assert "users.manage" in codes


@pytest.mark.asyncio
async def test_unknown_user_org_pair_has_no_permissions():
    import uuid
    async with AsyncSessionLocal() as session:
        codes = await load_permission_codes(session, uuid.uuid4(), uuid.uuid4())
        assert codes == set()
