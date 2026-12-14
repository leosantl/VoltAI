# backend/tests/integration/test_rls_bill_line_items.py
import uuid
import pytest
from sqlalchemy import text
from app.db import tenant_scoped_session


@pytest.mark.asyncio
async def test_org_a_cannot_read_org_b_bill_line_item():
    suffix = uuid.uuid4()
    async for session in tenant_scoped_session(None):
        rows = (await session.execute(text(
            "INSERT INTO organizations (name) VALUES "
            f"('LineItem Iso A {suffix}'), ('LineItem Iso B {suffix}') RETURNING id, name"
        ))).all()
        await session.commit()
    by_name = {name: str(oid) for oid, name in rows}
    org_a_id = by_name[f"LineItem Iso A {suffix}"]
    org_b_id = by_name[f"LineItem Iso B {suffix}"]

    async for session in tenant_scoped_session(org_a_id):
        site_id = (await session.execute(text(
            "INSERT INTO sites (organization_id, name, area_m2) VALUES (:o, 'Iso Site', 100) "
            "RETURNING id"), {"o": org_a_id})).scalar()
        ua_id = (await session.execute(text(
            "INSERT INTO utility_accounts (organization_id, site_id, utility_provider_name, "
            "account_number) VALUES (:o, :s, 'Prov', 'A1') RETURNING id"),
            {"o": org_a_id, "s": site_id})).scalar()
        ds_id = (await session.execute(text(
            "INSERT INTO data_sources (organization_id, type, name) VALUES "
            "(:o, 'spreadsheet', 'up') RETURNING id"), {"o": org_a_id})).scalar()
        batch_id = (await session.execute(text(
            "INSERT INTO ingestion_batches (organization_id, data_source_id, status) "
            "VALUES (:o, :d, 'succeeded') RETURNING id"), {"o": org_a_id, "d": ds_id})).scalar()
        file_id = (await session.execute(text(
            "INSERT INTO files (organization_id, bucket_key, original_filename, mime_type, "
            "size_bytes, purpose) VALUES (:o, 'k', 'f.csv', 'text/csv', 10, 'bill_source') "
            "RETURNING id"), {"o": org_a_id})).scalar()
        bill_id = (await session.execute(text(
            "INSERT INTO energy_bills (organization_id, utility_account_id, "
            "ingestion_batch_id, reference_month, issue_date, total_amount, "
            "total_consumption, source_file_id) VALUES (:o, :u, :b, '2026-01-01', "
            "'2026-01-10', 100, 100, :f) RETURNING id"),
            {"o": org_a_id, "u": ua_id, "b": batch_id, "f": file_id})).scalar()
        item_id = (await session.execute(text(
            "INSERT INTO bill_line_items (organization_id, energy_bill_id, description, "
            "category, quantity, unit, unit_price, amount) VALUES "
            "(:o, :bill, 'Consumo', 'energy', 100, 'kWh', 1.5, 150) RETURNING id"),
            {"o": org_a_id, "bill": bill_id})).scalar()
        await session.commit()

    async for session in tenant_scoped_session(org_b_id):
        result = await session.execute(text("SELECT id FROM bill_line_items WHERE id = :i"),
                                        {"i": item_id})
        assert result.first() is None
