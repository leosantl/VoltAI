import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_sites_table_rejects_non_positive_area():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Site Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Bad Site', 0)"),
                {"o": org_id})


@pytest.mark.asyncio
async def test_sites_table_rejects_non_positive_authorized_demand_when_present():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Site Migration Org 2 {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO sites (organization_id, name, area_m2, authorized_demand_kw) "
                "VALUES (:o, 'Bad Demand Site', 100, -5)"),
                {"o": org_id})


@pytest.mark.asyncio
async def test_sites_table_accepts_valid_row_without_region():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Site Migration Org 3 {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        site_id = (await conn.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Good Site', 250.5) "
            "RETURNING id"), {"o": org_id})).scalar()
        assert site_id is not None
