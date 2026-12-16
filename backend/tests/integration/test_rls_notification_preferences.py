import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_notification_preference():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('NotifPref Iso A {suffix}'), ('NotifPref Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id, org_b_id = by_name[f"NotifPref Iso A {suffix}"], by_name[f"NotifPref Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        user_id = (await session.execute(text(
            f"INSERT INTO users (email) VALUES ('notifpref-iso-{suffix}@test.local') RETURNING id"
        ))).scalar()
        pref_id = (await session.execute(text(
            "INSERT INTO notification_preferences (organization_id, user_id) "
            "VALUES (:o, :u) RETURNING id"), {"o": org_a_id, "u": user_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(
            text("SELECT id FROM notification_preferences WHERE id = :i"), {"i": pref_id})
        assert result.first() is None
