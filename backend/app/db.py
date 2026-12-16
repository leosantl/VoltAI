from collections.abc import AsyncGenerator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from app.config import settings
from app.tenancy.context import NULL_ORG_SENTINEL

engine = create_async_engine(settings.database_url, pool_pre_ping=True)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session


APP_ROLE_DATABASE_URL = settings.database_url.replace("voltai:voltai@", "voltai_app:voltai_app@")
app_engine = create_async_engine(APP_ROLE_DATABASE_URL, pool_pre_ping=True)
AppSessionLocal = async_sessionmaker(app_engine, expire_on_commit=False)


async def tenant_scoped_session(organization_id: str | None) -> AsyncGenerator[AsyncSession, None]:
    org_value = organization_id or NULL_ORG_SENTINEL
    async with AppSessionLocal() as session:
        async with session.begin():
            await session.execute(
                text("SELECT set_config('app.current_org', :org, true)"), {"org": org_value}
            )
            yield session


from fastapi import Depends
from app.auth.dependencies import get_current_session


async def get_db_for_session(session: dict = Depends(get_current_session)) -> AsyncGenerator[AsyncSession, None]:
    async for db in tenant_scoped_session(session.get("organization_id")):
        yield db


from app.audit.interceptor import register_audit_interceptor

register_audit_interceptor(AppSessionLocal)


PLATFORM_ROLE_DATABASE_URL = settings.database_url.replace("voltai:voltai@", "voltai_platform:voltai_platform@")
platform_engine = create_async_engine(PLATFORM_ROLE_DATABASE_URL, pool_pre_ping=True)
PlatformSessionLocal = async_sessionmaker(platform_engine, expire_on_commit=False)


async def platform_scoped_session() -> AsyncGenerator[AsyncSession, None]:
    """M10-3 (ADR-0023): the ONLY session factory in this codebase that bypasses RLS, used
    exclusively by `routes_platform.py`. Never set `app.current_org` here -- voltai_platform's
    BYPASSRLS attribute means every query already sees every organization's rows regardless."""
    async with PlatformSessionLocal() as session:
        async with session.begin():
            yield session


register_audit_interceptor(PlatformSessionLocal)
