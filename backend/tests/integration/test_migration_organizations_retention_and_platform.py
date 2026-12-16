import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_organizations_gets_retention_policy_and_is_platform_with_safe_defaults():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('RetentionPlatform Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        row = (await conn.execute(text(
            "SELECT retention_policy, is_platform FROM organizations WHERE id = :i"),
            {"i": org_id})).one()
        assert row.retention_policy == {}
        assert row.is_platform is False


@pytest.mark.asyncio
async def test_organizations_retention_policy_accepts_arbitrary_json():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('RetentionPolicy Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        await conn.execute(text(
            "UPDATE organizations SET retention_policy = '{\"months\": 60}'::jsonb WHERE id = :i"),
            {"i": org_id})
        row = (await conn.execute(text(
            "SELECT retention_policy FROM organizations WHERE id = :i"), {"i": org_id})).one()
        assert row.retention_policy == {"months": 60}
