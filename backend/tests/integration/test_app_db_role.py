import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_voltai_app_role_exists_and_is_not_superuser():
    async with engine.connect() as conn:
        row = (await conn.execute(text(
            "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'voltai_app'"))).fetchone()
        assert row is not None
        assert row.rolsuper is False
        assert row.rolbypassrls is False
