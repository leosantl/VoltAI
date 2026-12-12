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
        log_id = (await conn.execute(text(
            "SELECT id FROM audit_logs WHERE organization_id = :o"), {"o": org_id})).scalar()
    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT id FROM audit_logs WHERE id = :i"), {"i": log_id})
    # Assert the SPECIFIC org-scoped row is invisible without context, not a global count --
    # a global count==0 assertion is permanently broken once any NULL-organization_id
    # (system-level) audit_log row exists, since those are always visible by RLS design
    # (see 0010's policy) and, as of Task 51's append-only migration, can never be deleted.
    assert result.first() is None  # no app.current_org set -> default deny for this org-scoped row
    await engine.dispose()
