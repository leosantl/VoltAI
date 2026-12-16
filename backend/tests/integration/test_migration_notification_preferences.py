import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org(conn) -> str:
    return (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('NotifPref Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()


async def _user(conn, suffix) -> str:
    return (await conn.execute(text(
        f"INSERT INTO users (email) VALUES ('notifpref-{suffix}@test.local') RETURNING id"
    ))).scalar()


@pytest.mark.asyncio
async def test_notification_preferences_accepts_a_valid_row_with_defaults():
    async with engine.begin() as conn:
        suffix = uuid.uuid4()
        org_id = await _org(conn)
        user_id = await _user(conn, suffix)
        row = (await conn.execute(text(
            "INSERT INTO notification_preferences (organization_id, user_id) "
            "VALUES (:o, :u) RETURNING muted_severities"),
            {"o": org_id, "u": user_id})).one()
        assert row.muted_severities == []


@pytest.mark.asyncio
async def test_notification_preferences_enforces_one_row_per_org_and_user():
    async with engine.begin() as conn:
        suffix = uuid.uuid4()
        org_id = await _org(conn)
        user_id = await _user(conn, suffix)
        await conn.execute(text(
            "INSERT INTO notification_preferences (organization_id, user_id) VALUES (:o, :u)"),
            {"o": org_id, "u": user_id})
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO notification_preferences (organization_id, user_id) VALUES (:o, :u)"),
                {"o": org_id, "u": user_id})
