import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from app.config import settings

APP_ROLE_URL = settings.database_url.replace("voltai:voltai@", "voltai_app:voltai_app@")


@pytest.mark.asyncio
async def test_audit_logs_invisible_cross_org_without_context():
    engine = create_async_engine(APP_ROLE_URL)
    async with engine.begin() as conn:
        await conn.execute(text("INSERT INTO organizations (name) VALUES ('Audit RLS Org')"))
        org_id = (await conn.execute(text(
            "SELECT id FROM organizations WHERE name='Audit RLS Org'"))).scalar()
        await conn.execute(text(
            "INSERT INTO audit_logs (organization_id, action, entity_type, entity_id) "
            "VALUES (:o, 'create', 'test_entity', :o)"), {"o": org_id})
    async with engine.connect() as conn:
        count = (await conn.execute(text("SELECT count(*) FROM audit_logs"))).scalar()
    assert count == 0  # no app.current_org set -> default deny
    await engine.dispose()
