import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_anomaly():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Anomaly Iso A {suffix}'), ('Anomaly Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Anomaly Iso A {suffix}"]
    org_b_id = by_name[f"Anomaly Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Iso Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        anomaly_id = (await session.execute(text(
            "INSERT INTO anomalies (organization_id, site_id, period_start, period_end, "
            "anomaly_type, severity, confidence, methodology_version, explanation_text) "
            "VALUES (:o, :s, '2026-01-01', '2026-01-01', 'spike', 'high', 0.8, 'spike.v1', "
            "'teste') RETURNING id"), {"o": org_a_id, "s": site_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM anomalies WHERE id = :a"),
                                         {"a": anomaly_id})
        assert result.first() is None
