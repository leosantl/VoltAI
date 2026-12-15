import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from app.main import app
from app.auth.cookies import COOKIE_NAME
from app.db import AsyncSessionLocal
from app.models.audit_log import AuditLog
from tests.integration.test_anomalies_list_route import _admin_cookie, _insert_anomaly


@pytest.mark.asyncio
async def test_resolve_requires_a_non_blank_cause_note(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id = await _insert_anomaly(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        missing = await client.post(f"/anomalies/{anomaly_id}/resolve", json={},
                                     cookies={COOKIE_NAME: cookie})
        blank = await client.post(f"/anomalies/{anomaly_id}/resolve", json={"cause_note": "   "},
                                   cookies={COOKIE_NAME: cookie})

    assert missing.status_code == 422
    assert blank.status_code == 422


@pytest.mark.asyncio
async def test_resolve_with_a_cause_note_succeeds_and_is_audited(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id = await _insert_anomaly(org_id)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/anomalies/{anomaly_id}/resolve",
                                  json={"cause_note": "Reparo de vazamento de ar comprimido confirmado."},
                                  cookies={COOKIE_NAME: cookie})

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "resolved"
    assert body["assumptions"]["resolution_note"] == "Reparo de vazamento de ar comprimido confirmado."
    assert "resolved_by_user_id" in body["assumptions"]
    assert "resolved_at" in body["assumptions"]

    async with AsyncSessionLocal() as session:
        audit_rows = (await session.execute(
            select(AuditLog).where(AuditLog.entity_type == "anomalies", AuditLog.action == "update")
        )).scalars().all()
    matching = [r for r in audit_rows if str(r.entity_id) == anomaly_id]
    assert matching, "resolving an anomaly must leave an audit_logs row (M3-3's 'auditavel')"
    assert matching[0].after["assumptions"]["resolution_note"] == (
        "Reparo de vazamento de ar comprimido confirmado."
    )


@pytest.mark.asyncio
async def test_resolve_rejects_an_already_resolved_anomaly(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    anomaly_id = await _insert_anomaly(org_id, status="resolved")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(f"/anomalies/{anomaly_id}/resolve",
                                  json={"cause_note": "nota"}, cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 409
