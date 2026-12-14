import uuid
from datetime import date
import pytest
from sqlalchemy import select
from app.db import AsyncSessionLocal
from app.models.audit_log import AuditLog
from app.models.organization import Organization
from app.models.site import Site
from app.models.utility_account import UtilityAccount
from app.models.data_source import DataSource
from app.models.ingestion_batch import IngestionBatch
from app.models.file import File
from app.models.energy_bill import EnergyBill


@pytest.mark.asyncio
async def test_insert_and_update_on_energy_bills_are_captured_in_audit_logs():
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org = Organization(name=f"Audit Bill Org {suffix}")
        session.add(org)
        await session.flush()
        site = Site(organization_id=org.id, name="Site", area_m2=1)
        session.add(site)
        await session.flush()
        ua = UtilityAccount(organization_id=org.id, site_id=site.id,
                             utility_provider_name="P", account_number=str(suffix))
        session.add(ua)
        await session.flush()
        ds = DataSource(organization_id=org.id, type="spreadsheet", name="up")
        session.add(ds)
        await session.flush()
        batch = IngestionBatch(organization_id=org.id, data_source_id=ds.id, status="succeeded")
        session.add(batch)
        await session.flush()
        source_file = File(organization_id=org.id, bucket_key="k", original_filename="f.csv",
                            mime_type="text/csv", size_bytes=1, purpose="bill_source")
        session.add(source_file)
        await session.flush()

        bill = EnergyBill(
            organization_id=org.id, utility_account_id=ua.id, ingestion_batch_id=batch.id,
            reference_month=date(2026, 1, 1), issue_date=date(2026, 1, 10),
            total_amount="100.00", total_consumption="10.000", source_file_id=source_file.id,
        )
        session.add(bill)
        await session.commit()
        bill_id = bill.id

        bill.status = "audited"
        await session.commit()

    async with AsyncSessionLocal() as session:
        rows = (await session.execute(
            select(AuditLog).where(AuditLog.entity_type == "energy_bills",
                                    AuditLog.entity_id == bill_id)
            .order_by(AuditLog.created_at.asc())
        )).scalars().all()
    assert len(rows) == 2
    assert rows[0].action == "create"
    assert rows[1].action == "update"
    assert rows[1].before.get("status") == "imported"
