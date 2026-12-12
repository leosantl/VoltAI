import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_roles_table_exists():
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT to_regclass('roles')"))
        assert result.scalar() is not None
