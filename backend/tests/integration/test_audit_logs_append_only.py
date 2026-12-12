import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_update_on_audit_logs_is_rejected():
    async for session in tenant_scoped_session(None):
        await session.execute(text(
            "INSERT INTO audit_logs (action, entity_type, entity_id) "
            "VALUES ('create', 'test_entity', gen_random_uuid()) RETURNING id"))
        log_id = (await session.execute(text(
            "SELECT id FROM audit_logs ORDER BY created_at DESC LIMIT 1"))).scalar()
        await session.commit()

    with pytest.raises(DBAPIError):
        async for session in tenant_scoped_session(None):
            await session.execute(text(
                "UPDATE audit_logs SET action = 'tampered' WHERE id = :i"), {"i": log_id})
            await session.commit()


@pytest.mark.asyncio
async def test_delete_on_audit_logs_is_rejected():
    async for session in tenant_scoped_session(None):
        await session.execute(text(
            "INSERT INTO audit_logs (action, entity_type, entity_id) "
            "VALUES ('create', 'test_entity', gen_random_uuid()) RETURNING id"))
        log_id = (await session.execute(text(
            "SELECT id FROM audit_logs ORDER BY created_at DESC LIMIT 1"))).scalar()
        await session.commit()

    with pytest.raises(DBAPIError):
        async for session in tenant_scoped_session(None):
            await session.execute(text("DELETE FROM audit_logs WHERE id = :i"), {"i": log_id})
            await session.commit()
