import pytest
from sqlalchemy import text


@pytest.mark.asyncio
async def test_can_ping_database():
    from app.db import engine
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT 1"))
        assert result.scalar() == 1
