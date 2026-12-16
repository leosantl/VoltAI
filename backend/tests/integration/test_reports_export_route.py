import pytest
from httpx import ASGITransport, AsyncClient
from app.main import app
from app.auth.cookies import COOKIE_NAME
from tests.integration.test_meters_route_create import _admin_cookie


@pytest.mark.asyncio
async def test_export_executive_report_as_csv_persists_a_file_row(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/reports/executive/export?format=csv", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 201
    body = resp.json()
    assert body["organization_id"] == org_id
    assert body["purpose"] == "export"
    assert body["mime_type"] == "text/csv"


@pytest.mark.asyncio
async def test_export_executive_report_as_xlsx_and_pdf(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        xlsx_resp = await client.post(
            "/reports/executive/export?format=xlsx", cookies={COOKIE_NAME: cookie})
        pdf_resp = await client.post(
            "/reports/executive/export?format=pdf", cookies={COOKIE_NAME: cookie})
    assert xlsx_resp.json()["mime_type"].endswith("sheet")
    assert pdf_resp.json()["mime_type"] == "application/pdf"


@pytest.mark.asyncio
async def test_export_rejects_an_unsupported_format(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/reports/executive/export?format=docx", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_export_rejects_an_unsupported_report_type(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            "/reports/bogus/export?format=csv", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 422
