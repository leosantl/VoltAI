import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _org(conn) -> str:
    return (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('FeatureFlag Migration Org {uuid.uuid4()}') "
        "RETURNING id"))).scalar()


@pytest.mark.asyncio
async def test_feature_flags_accepts_a_valid_row_defaulting_to_enabled():
    async with engine.begin() as conn:
        org_id = await _org(conn)
        row = (await conn.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key) "
            "VALUES (:o, 'm8_iot_integration_hub') RETURNING enabled"),
            {"o": org_id})).one()
        assert row.enabled is True


@pytest.mark.asyncio
async def test_feature_flags_rejects_an_unknown_module_key():
    async with engine.begin() as conn:
        org_id = await _org(conn)
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO feature_flags (organization_id, module_key) VALUES (:o, 'bogus')"),
                {"o": org_id})


@pytest.mark.asyncio
async def test_feature_flags_enforces_one_row_per_org_and_module():
    async with engine.begin() as conn:
        org_id = await _org(conn)
        await conn.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key) "
            "VALUES (:o, 'm9_notification_center')"), {"o": org_id})
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO feature_flags (organization_id, module_key) "
                "VALUES (:o, 'm9_notification_center')"), {"o": org_id})
