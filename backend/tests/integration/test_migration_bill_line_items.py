# backend/tests/integration/test_migration_bill_line_items.py
import uuid
import pytest
from sqlalchemy import text
from app.db import engine


async def _seed_bill(conn, suffix):
    org_id = (await conn.execute(text(
        f"INSERT INTO organizations (name) VALUES ('LineItem Migration Org {suffix}') "
        "RETURNING id"))).scalar()
    site_id = (await conn.execute(text(
        "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'LI Site', 100) "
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
    bill_id = (await conn.execute(text(
        "INSERT INTO energy_bills (organization_id, utility_account_id, ingestion_batch_id, "
        "reference_month, issue_date, total_amount, total_consumption, source_file_id) "
        "VALUES (:o, :u, :b, '2026-01-01', '2026-01-10', 100, 100, :f) RETURNING id"),
        {"o": org_id, "u": ua_id, "b": batch_id, "f": file_id})).scalar()
    return org_id, bill_id


@pytest.mark.asyncio
async def test_bill_line_items_requires_unit_for_energy_category():
    async with engine.begin() as conn:
        org_id, bill_id = await _seed_bill(conn, uuid.uuid4())
        with pytest.raises(Exception):
            await conn.execute(text(
                "INSERT INTO bill_line_items (organization_id, energy_bill_id, description, "
                "category, quantity, unit_price, amount) VALUES "
                "(:o, :b, 'Consumo', 'energy', 100, 1.5, 150)"),
                {"o": org_id, "b": bill_id})


@pytest.mark.asyncio
async def test_bill_line_items_accepts_valid_row_with_unit():
    async with engine.begin() as conn:
        org_id, bill_id = await _seed_bill(conn, uuid.uuid4())
        item_id = (await conn.execute(text(
            "INSERT INTO bill_line_items (organization_id, energy_bill_id, description, "
            "category, quantity, unit, unit_price, amount) VALUES "
            "(:o, :b, 'Consumo', 'energy', 100, 'kWh', 1.5, 150) RETURNING id"),
            {"o": org_id, "b": bill_id})).scalar()
        assert item_id is not None


@pytest.mark.asyncio
async def test_bill_line_items_tax_category_does_not_require_unit():
    async with engine.begin() as conn:
        org_id, bill_id = await _seed_bill(conn, uuid.uuid4())
        item_id = (await conn.execute(text(
            "INSERT INTO bill_line_items (organization_id, energy_bill_id, description, "
            "category, quantity, unit_price, amount) VALUES "
            "(:o, :b, 'ICMS', 'tax', 1, 30, 30) RETURNING id"),
            {"o": org_id, "b": bill_id})).scalar()
        assert item_id is not None
