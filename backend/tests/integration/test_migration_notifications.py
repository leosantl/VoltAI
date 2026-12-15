import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org_and_user(conn) -> tuple:
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Notif Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()
    user_id = (await conn.execute(text(
        f"INSERT INTO users (email) VALUES ('notif-{uuid.uuid4()}@test.local') RETURNING id"
    ))).scalar()
    return org_id, user_id


@pytest.mark.asyncio
async def test_notifications_table_rejects_an_unknown_type():
    async with engine.begin() as conn:
        org_id, user_id = await _org_and_user(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO notifications (organization_id, user_id, type, severity, title, body) "
                "VALUES (:o, :u, 'bogus', 'warning', 'Titulo', 'Corpo')"),
                {"o": org_id, "u": user_id})


@pytest.mark.asyncio
async def test_notifications_table_accepts_a_valid_row_with_defaults():
    async with engine.begin() as conn:
        org_id, user_id = await _org_and_user(conn)
        row = (await conn.execute(text(
            "INSERT INTO notifications (organization_id, user_id, type, severity, title, body) "
            "VALUES (:o, :u, 'action_plan_overdue', 'warning', 'Titulo', 'Corpo') "
            "RETURNING id, channel, status"), {"o": org_id, "u": user_id})).one()
        assert row.channel == "in_app"
        assert row.status == "sent"
