import uuid
import pytest
from sqlalchemy import text
from app.db import engine


@pytest.mark.asyncio
async def test_meter_readings_table_requires_meter_id_and_has_index():
    async with engine.begin() as conn:
        org_id = (await conn.execute(text(
            f"INSERT INTO organizations (name) VALUES ('MR Migration Org {uuid.uuid4()}') "
            "RETURNING id"))).scalar()
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO meter_readings (organization_id, ts, value, unit, reading_type) "
                "VALUES (:o, now(), 10, 'kWh', 'interval')"), {"o": org_id})

    # A separate transaction is required here: Postgres aborts the enclosing
    # transaction after the expected error above, so any further statement on
    # that same connection/transaction would fail regardless of whether the
    # index exists.
    async with engine.begin() as conn:
        index_exists = (await conn.execute(text(
            "SELECT indexname FROM pg_indexes WHERE tablename = 'meter_readings' "
            "AND indexname = 'ix_meter_readings_meter_id_ts'"
        ))).first()
        assert index_exists is not None
