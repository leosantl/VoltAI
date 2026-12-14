import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal, tenant_scoped_session
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership
from app.models.file import File
from app.models.ingestion_batch import IngestionBatch


async def _admin_cookie(monkeypatch):
    async with AsyncSessionLocal() as session:
        await seed_all(session)
        await session.commit()
        admin = (await session.execute(select(User).where(User.email == DEMO_USER_EMAIL))).scalar_one()
        membership = (await session.execute(
            select(Membership).where(Membership.user_id == admin.id))).scalar_one()
    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id = await store.create(
        {"user_id": str(admin.id), "organization_id": str(membership.organization_id)})
    return sign_session_id(session_id), str(membership.organization_id)


@pytest.mark.asyncio
async def test_import_bill_preserves_original_file_even_when_parsing_fails(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, org_id = await _admin_cookie(monkeypatch)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Bill Site {uuid.uuid4()}",
                                                    "area_m2": 100}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "Prov",
            "account_number": f"ACC-{uuid.uuid4()}"}, cookies={COOKIE_NAME: cookie})).json()

        # Header-only CSV: guaranteed to fail parsing (zero data rows), per Task 21.
        csv_content = (
            "reference_month,issue_date,due_date,total_amount,total_consumption,unit,"
            "declared_tariff_modality,line_description,line_category,line_quantity,line_unit,"
            "line_unit_price,line_amount\n"
        ).encode("utf-8")
        resp = await client.post(
            "/energy-bills/import",
            data={"utility_account_id": ua["id"]},
            files={"file": ("bill.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "failed"
    assert body["energy_bill_id"] is None

    async for session in tenant_scoped_session(org_id):
        batch = (await session.execute(
            select(IngestionBatch).where(IngestionBatch.id == uuid.UUID(body["id"]))
        )).scalar_one()
        file_row = (await session.execute(
            select(File).where(File.ingestion_batch_id == batch.id)
        )).scalar_one()
    assert file_row.purpose == "bill_source"
    assert file_row.original_filename == "bill.csv"


@pytest.mark.asyncio
async def test_import_bill_rejects_unknown_utility_account_id(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, _ = await _admin_cookie(monkeypatch)
    csv_content = b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,declared_tariff_modality,line_description,line_category,line_quantity,line_unit,line_unit_price,line_amount\n"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/energy-bills/import",
            data={"utility_account_id": str(uuid.uuid4())},
            files={"file": ("bill.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 404


from app.models.organization import Organization
from app.models.site import Site as SiteModel
from app.models.utility_account import UtilityAccount as UtilityAccountModel


@pytest.mark.asyncio
async def test_import_bill_does_not_resolve_another_orgs_utility_account(monkeypatch):
    from app import storage as storage_module
    storage_module._reset_file_storage_for_tests()
    cookie, _ = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Bill Import Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        site_b = SiteModel(organization_id=org_b.id, name=f"Org B Site {suffix}", area_m2=1)
        session.add(site_b)
        await session.flush()
        ua_b = UtilityAccountModel(organization_id=org_b.id, site_id=site_b.id,
                                    utility_provider_name="Prov B", account_number=f"B-{suffix}")
        session.add(ua_b)
        await session.commit()
        ua_b_id = ua_b.id

    csv_content = b"reference_month,issue_date,due_date,total_amount,total_consumption,unit,declared_tariff_modality,line_description,line_category,line_quantity,line_unit,line_unit_price,line_amount\n"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/energy-bills/import",
            data={"utility_account_id": str(ua_b_id)},
            files={"file": ("bill.csv", csv_content, "text/csv")},
            cookies={COOKIE_NAME: cookie},
        )
    assert resp.status_code == 404
