import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine
from app.config import settings


@pytest_asyncio.fixture
async def async_engine_as_app_role():
    url = settings.database_url.replace("voltai:voltai@", "voltai_app:voltai_app@")
    engine = create_async_engine(url)
    yield engine
    await engine.dispose()
