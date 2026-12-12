import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.permission import Permission
from app.models.role import Role
from app.seed import seed_permissions_and_system_roles


@pytest.mark.asyncio
async def test_seed_creates_permissions_and_system_roles():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()
        codes = {p.code for p in (await session.execute(select(Permission))).scalars()}
        assert {"users.manage", "users.view", "memberships.manage"} <= codes
        names = {r.name for r in (await session.execute(select(Role))).scalars()}
        assert {"org_admin", "facility_manager", "auditor", "executive_viewer"} <= names


@pytest.mark.asyncio
async def test_seed_is_idempotent():
    async with AsyncSessionLocal() as session:
        await seed_permissions_and_system_roles(session)
        await session.commit()
        await seed_permissions_and_system_roles(session)
        await session.commit()  # must not raise a unique-violation on second run
