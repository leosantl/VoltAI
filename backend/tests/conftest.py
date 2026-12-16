import pytest_asyncio
from sqlalchemy.ext.asyncio import create_async_engine
from app.config import settings
from app.db import app_engine, engine as global_engine, platform_engine


@pytest_asyncio.fixture
async def async_engine_as_app_role():
    url = settings.database_url.replace("voltai:voltai@", "voltai_app:voltai_app@")
    engine = create_async_engine(url)
    yield engine
    await engine.dispose()


@pytest_asyncio.fixture(autouse=True)
async def _dispose_engine_after_test():
    """Dispose the global pooled engines after every test.

    Pooled asyncpg connections are bound to the event loop active when they
    were created. pytest-asyncio gives each test function its own event
    loop, so a connection checked out by one test and left in the pool can
    be handed to the next test's `tenant_scoped_session(...)` call after its
    original loop has already closed, surfacing as a bare
    `RuntimeError: Event loop is closed` (not a `DisconnectionError`, so
    SQLAlchemy's disconnect-retry logic never kicks in).

    This fixture used to live only in tests/integration/conftest.py, so it
    never applied to sibling files directly under tests/ (e.g.
    test_tenancy_isolation.py) that also use the module-level app_engine.
    It is defined here at the top level so it applies to every test under
    tests/, regardless of location.

    `platform_engine` (ADR-0023's BYPASSRLS role) is disposed here for the
    exact same reason: once more than one test function in a session calls
    `platform_scoped_session()`, its pooled connection is just as liable to
    be handed across a closed event loop boundary as `app_engine`'s.
    """
    yield
    await global_engine.dispose()
    await app_engine.dispose()
    await platform_engine.dispose()
