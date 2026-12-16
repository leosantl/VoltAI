import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import AsyncSessionLocal
from app.models.file import File
from app.models.organization import Organization
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_download_a_just_exported_report(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        export_resp = await client.post(
            "/reports/executive/export?format=csv", cookies={COOKIE_NAME: cookie})
        file_id = export_resp.json()["id"]
        download_resp = await client.get(
            f"/reports/exports/{file_id}/download", cookies={COOKIE_NAME: cookie})
    assert download_resp.status_code == 200
    assert download_resp.headers["content-type"] == "text/csv"
    assert b"label,value,unit,source_table,source_ids" in download_resp.content


@pytest.mark.asyncio
async def test_downloading_a_non_export_file_is_rejected(monkeypatch):
    # Only files with purpose='export' are servable through this route -- a bill_source/evidence
    # file needs a different, more tightly-scoped download path (out of this phase's scope),
    # never this generic reports endpoint.
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncSessionLocal() as session:
        f = File(organization_id=uuid.UUID(org_id), bucket_key="x/y.csv",
                  original_filename="y.csv", mime_type="text/csv", size_bytes=1,
                  purpose="evidence")
        session.add(f)
        await session.commit()
        file_id = f.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/reports/exports/{file_id}/download", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_downloading_another_orgs_export_404s(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()
    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Reports Download Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        f = File(organization_id=org_b.id, bucket_key="x/y.csv", original_filename="y.csv",
                  mime_type="text/csv", size_bytes=1, purpose="export")
        session.add(f)
        await session.commit()
        file_id = f.id

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/reports/exports/{file_id}/download", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404
