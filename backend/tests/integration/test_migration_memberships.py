import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_memberships_table_exists():
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT to_regclass('memberships')"))
        assert result.scalar() is not None


@pytest.mark.asyncio
async def test_duplicate_org_user_pair_is_rejected():
    async with engine.begin() as conn:
        org = (await conn.execute(text(
            "INSERT INTO organizations (name) VALUES ('Dup Test') RETURNING id"))).scalar()
        user = (await conn.execute(text(
            "INSERT INTO users (email) VALUES ('dup@test.local') RETURNING id"))).scalar()
        role = (await conn.execute(text(
            "INSERT INTO roles (name, is_system_role) VALUES ('role_x', true) RETURNING id"))).scalar()
        await conn.execute(text(
            "INSERT INTO memberships (organization_id, user_id, role_id) VALUES (:o, :u, :r)"),
            {"o": org, "u": user, "r": role})
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO memberships (organization_id, user_id, role_id) VALUES (:o, :u, :r)"),
                {"o": org, "u": user, "r": role})
