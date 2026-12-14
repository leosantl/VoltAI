import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _seed_prereqs(conn, suffix):
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('Bill Migration Org {suffix}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'B Site', 100) "
        "RETURNING id"), {"o": org_id})).scalar()
    ua_id = (await conn.execute(text(
        "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
        "account_number) VALUES (:o, :s, 'Prov', 'A1') RETURNING id"),
        {"o": org_id, "s": site_id})).scalar()
    ds_id = (await conn.execute(text(
        "INSERT INTO data_sources (organization_id, type, name) VALUES (:o, 'spreadsheet', 'up') "
        "RETURNING id"), {"o": org_id})).scalar()
    batch_id = (await conn.execute(text(
        "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
        "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_id, "d": ds_id})).scalar()
    file_id = (await conn.execute(text(
        "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
        "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
        "RETURNING id"), {"o": org_id})).scalar()
    return org_id, ua_id, batch_id, file_id


@pytest.mark.asyncio
async def test_energy_bills_table_rejects_negative_total_amount():
    async with engine.begin() as conn:
        org_id, ua_id, batch_id, file_id = await _seed_prereqs(conn, uuid.uuid4())
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, "
                "ingestion_batch_id, reference_month, issue_date, total_amount, "
                "total_consumption, source_file_id) VALUES (:o, :u, :b, '2026-01-01', "
                "'2026-01-10', -1, 100, :f)"),
                {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id})


@pytest.mark.asyncio
async def test_energy_bills_table_accepts_valid_row():
    async with engine.begin() as conn:
        org_id, ua_id, batch_id, file_id = await _seed_prereqs(conn, uuid.uuid4())
        bill_id = (await conn.execute(text(
            "INSERT INTO energy_bills (organization_id, utility_account_id, "
            "ingestion_batch_id, reference_month, issue_date, total_amount, "
            "total_consumption, source_file_id) VALUES (:o, :u, :b, '2026-01-01', "
            "'2026-01-10', 1500.00, 1000.000, :f) RETURNING id"),
            {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id})).scalar()
        assert bill_id is not None


@pytest.mark.asyncio
async def test_energy_bills_table_rejects_due_date_before_issue_date():
    async with engine.begin() as conn:
        org_id, ua_id, batch_id, file_id = await _seed_prereqs(conn, uuid.uuid4())
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO energy_bills (organization_id, utility_account_id, "
                "ingestion_batch_id, reference_month, issue_date, due_date, total_amount, "
                "total_consumption, source_file_id) VALUES (:o, :u, :b, '2026-01-01', "
                "'2026-01-10', '2026-01-01', 100, 100, :f)"),
                {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id})
