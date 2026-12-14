import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_tariff():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('Tariff Iso A {suffix}'), ('Tariff Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"Tariff Iso A {suffix}"]
    org_b_id = by_name[f"Tariff Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Iso Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        ua_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Prov', 'A1') RETURNING id"),
            {"o": org_a_id, "s": site_id})).scalar()
        tariff_id = (await session.execute(text(
            "INSERT INTO tariffs (organization_id, utility_account_id, effective_from) "
            "VALUES (:o, :u, '2026-01-01') RETURNING id"),
            {"o": org_a_id, "u": ua_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM tariffs WHERE id = :t"),
                                        {"t": tariff_id})
        assert result.first() is None
