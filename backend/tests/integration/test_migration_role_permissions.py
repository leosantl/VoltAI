import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_role_permissions_table_exists():
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT to_regclass('role_permissions')"))
        assert result.scalar() is not None
