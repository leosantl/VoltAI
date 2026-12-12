import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from app.config import settings

APP_ROLE_URL = settings.database_url.replace("voltai:voltai@", "voltai_app:voltai_app@")


@pytest.mark.asyncio
async def test_memberships_invisible_without_current_org_set():
    engine = create_async_engine(APP_ROLE_URL)
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT count(*) FROM memberships"))
        assert result.scalar() == 0  # RLS default-denies: no app.current_org set
    await engine.dispose()
