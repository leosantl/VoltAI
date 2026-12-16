import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_notifications_accepts_the_new_escalation_type():
    async with engine.begin() as conn:
        suffix = uuid.uuid4()
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Escalation Widen Org {suffix}') "
            "RETURNING id"))).scalar()
        user_id = (await conn.execute(text(
            f"INSERT INTO users (email) VALUES ('escalation-widen-{suffix}@test.local') "
            "RETURNING id"))).scalar()
        row = (await conn.execute(text(
            "INSERT INTO notifications (organization_id, user_id, type, severity, title, body) "
            "VALUES (:o, :u, 'escalation', 'critical', 't', 'b') RETURNING type"),
            {"o": org_id, "u": user_id})).one()
        assert row.type == "escalation"


@pytest.mark.asyncio
async def test_notifications_still_rejects_an_unknown_type():
    async with engine.begin() as conn:
        suffix = uuid.uuid4()
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Escalation Widen Org2 {suffix}') "
            "RETURNING id"))).scalar()
        user_id = (await conn.execute(text(
            f"INSERT INTO users (email) VALUES ('escalation-widen2-{suffix}@test.local') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO notifications (organization_id, user_id, type, severity, title, "
                "body) VALUES (:o, :u, 'bogus_type', 'critical', 't', 'b')"),
                {"o": org_id, "u": user_id})
