import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_regions_table_exists_with_self_referencing_fk():
    async with engine.begin() as conn:
        exists = (await conn.execute(text("SELECT to_regclass('regions')"))).scalar()
        assert exists is not None

        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('Region Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        parent_id = (await conn.execute(text(
            "INSERT INTO regions (organization_id, name) VALUES (:o, 'North') RETURNING id"),
            {"o": org_id})).scalar()
        child_id = (await conn.execute(text(
            "INSERT INTO regions (organization_id, name, parent_region_id) "
            "VALUES (:o, 'North-East', :p) RETURNING id"),
            {"o": org_id, "p": parent_id})).scalar()
        assert child_id is not None
