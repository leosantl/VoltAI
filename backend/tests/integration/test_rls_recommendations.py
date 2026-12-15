import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_recommendation():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Reco Iso A {suffix}'), ('Reco Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Reco Iso A {suffix}"]
    org_b_id = by_name[f"Reco Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Iso Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        reco_id = (await session.execute(text(
            "INSERT INTO recommendations (organization_id, site_id, title, "
            "estimated_savings_amount, confidence, priority_score) "
            "VALUES (:o, :s, 'Teste', 100.00, 0.8, 40.000) RETURNING id"),
            {"o": org_a_id, "s": site_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM recommendations WHERE id = :r"),
                                         {"r": reco_id})
        assert result.first() is None
