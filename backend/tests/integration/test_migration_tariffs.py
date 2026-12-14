import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_tariffs_table_rejects_effective_to_before_effective_from():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Tariff Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        site_id = (await conn.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'T Site', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        ua_id = (await conn.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Concessionaria X', 'ACC-1') RETURNING id"),
            {"o": org_id, "s": site_id})).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO tariffs (organization_id, utility_account_id, effective_from, "
                "effective_to) VALUES (:o, :u, '2026-02-01', '2026-01-01')"),
                {"o": org_id, "u": ua_id})


@pytest.mark.asyncio
async def test_tariffs_table_accepts_valid_row():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Tariff Migration Org 2 {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        site_id = (await conn.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'T Site 2', 100) "
            "RETURNING id"), {"o": org_id})).scalar()
        ua_id = (await conn.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Concessionaria Y', 'ACC-2') RETURNING id"),
            {"o": org_id, "s": site_id})).scalar()
        tariff_id = (await conn.execute(text(
            "INSERT INTO tariffs (organization_id, utility_account_id, effective_from) "
            "VALUES (:o, :u, '2026-01-01') RETURNING id"), {"o": org_id, "u": ua_id})).scalar()
        assert tariff_id is not None
