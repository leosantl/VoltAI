import uuid
import pytest
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.models.organization import Organization
from app.tenancy.feature_flags import is_module_enabled


@pytest.mark.asyncio
async def test_a_module_with_no_flag_row_is_enabled_by_default():
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"FeatureFlagHelper NoRow {uuid.uuid4()}")
        session.add(org)
        await session.commit()
        org_id = str(org.id)

    async for db in tenant_scoped_session(org_id):
        enabled = await is_module_enabled(db, org_id, "m8_iot_integration_hub")
        assert enabled is True


@pytest.mark.asyncio
async def test_a_module_explicitly_disabled_returns_false():
    from sqlalchemy import text
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"FeatureFlagHelper Disabled {uuid.uuid4()}")
        session.add(org)
        await session.commit()
        org_id = str(org.id)

    async for db in tenant_scoped_session(org_id):
        await db.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key, enabled) "
            "VALUES (:o, 'm8_iot_integration_hub', false)"), {"o": org_id})
        await db.commit()

    async for db in tenant_scoped_session(org_id):
        enabled = await is_module_enabled(db, org_id, "m8_iot_integration_hub")
        assert enabled is False
