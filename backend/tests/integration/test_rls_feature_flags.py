import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_feature_flag():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('FeatureFlag Iso A {suffix}'), ('FeatureFlag Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"FeatureFlag Iso A {suffix}"]
    org_b_id = by_name[f"FeatureFlag Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        flag_id = (await session.execute(text(
            "INSERT INTO feature_flags (organization_id, module_key, enabled) "
            "VALUES (:o, 'm8_iot_integration_hub', false) RETURNING id"),
            {"o": org_a_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM feature_flags WHERE id = :i"),
                                         {"i": flag_id})
        assert result.first() is None
