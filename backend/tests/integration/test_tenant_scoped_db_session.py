import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session
from app.tenancy.context import NULL_ORG_SENTINEL


@pytest.mark.asyncio
async def test_queries_only_see_rows_for_the_set_org(async_engine_as_app_role):
    # fixture `async_engine_as_app_role` provided by conftest (Task 44b) using voltai_app creds
    async with async_engine_as_app_role.begin() as conn:
        await conn.execute(text("INSERT INTO organizations (name) VALUES ('Org A'), ('Org B')"))
    async with async_engine_as_app_role.connect() as conn:
        result = await conn.execute(
            text("SELECT id FROM organizations WHERE name IN ('Org A','Org B') ORDER BY name"))
        org_a_id, org_b_id = [row[0] for row in result]

    async for session in tenant_scoped_session(str(org_a_id)):
        await session.execute(text(
            "INSERT INTO roles (organization_id, name, is_system_role) VALUES (:o, 'r_a', false)"),
            {"o": org_a_id})
        await session.commit()

    async for session in tenant_scoped_session(str(org_b_id)):
        rows = (await session.execute(text("SELECT name FROM roles WHERE name = 'r_a'"))).scalars().all()
        assert rows == []  # Org B's transaction never sees Org A's row

    async for session in tenant_scoped_session(str(org_a_id)):
        rows = (await session.execute(text("SELECT name FROM roles WHERE name = 'r_a'"))).scalars().all()
        assert rows == ["r_a"]
