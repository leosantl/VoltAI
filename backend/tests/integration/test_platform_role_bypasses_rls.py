import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session, platform_scoped_session


@pytest.mark.asyncio
async def test_platform_scoped_session_sees_rows_across_organizations():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Platform Role Org A {suffix}'), ('Platform Role Org B {suffix}') "
            "RETURNING id, name"))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Platform Role Org A {suffix}"]
    org_b_id = by_name[f"Platform Role Org B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        await session.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key, enabled) "
            "VALUES (:o, 'm8_iot_integration_hub', false)"), {"o": org_a_id})
        await session.commit()
    async for session in tenant_scoped_session(org_b_id):
        await session.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key, enabled) "
            "VALUES (:o, 'm9_notification_center', false)"), {"o": org_b_id})
        await session.commit()

    async for session in platform_scoped_session():
        result = (await session.execute(text(
            "SELECT organization_id FROM feature_flags WHERE organization_id IN (:a, :b)"),
            {"a": org_a_id, "b": org_b_id})).scalars().all()
        assert {str(r) for r in result} == {org_a_id, org_b_id}
