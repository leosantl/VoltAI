import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_notification():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Notif Iso A {suffix}'), ('Notif Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Notif Iso A {suffix}"]
    org_b_id = by_name[f"Notif Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        user_id = (await session.execute(text(
            f"INSERT INTO users (email) VALUES ('notif-iso-{suffix}@test.local') RETURNING id"
        ))).scalar()
        notif_id = (await session.execute(text(
            "INSERT INTO notifications (organization_id, user_id, type, severity, title, body) "
            "VALUES (:o, :u, 'action_plan_overdue', 'warning', 'Titulo', 'Corpo') RETURNING id"),
            {"o": org_a_id, "u": user_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM notifications WHERE id = :n"),
                                         {"n": notif_id})
        assert result.first() is None
