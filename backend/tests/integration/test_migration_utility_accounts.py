import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_utility_accounts_requires_site_id():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('UA Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO utility_accounts (organization_id, utility_provider_name, "
                "account_number, commodity) VALUES (:o, 'Concessionaria X', '123', 'electricity')"),
                {"o": org_id})


@pytest.mark.asyncio
async def test_utility_accounts_rejects_unknown_commodity():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('UA Migration Org 2 {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        site_id = (await conn.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'UA Site', 10) "
            "RETURNING id"), {"o": org_id})).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
                "account_number, commodity) VALUES (:o, :s, 'Concessionaria X', '123', 'plasma')"),
                {"o": org_id, "s": site_id})
