import uuid
import pytest
from httpx import ASGITransport, AsyncClient
from fakeredis.aioredis import FakeRedis
from sqlalchemy import select
from app.main import app
from app.auth import dependencies
from app.auth.session import SessionStore
from app.auth.cookies import sign_session_id, COOKIE_NAME
from app.db import AsyncSessionLocal
from app.seed import seed_all, DEMO_USER_EMAIL
from app.models.user import User
from app.models.membership import Membership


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
async def test_post_and_get_tariffs_scoped_to_session_org(monkeypatch):
    cookie, org_id = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Tariff Site {uuid.uuid4()}",
                                                    "area_m2": 100}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "Concessionaria Z",
            "account_number": f"ACC-{uuid.uuid4()}"}, cookies={COOKIE_NAME: cookie})).json()

        resp = await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "modality": "convencional",
            "effective_from": "2026-01-01", "rates": {"te": 0.75, "tusd": 0.35},
        }, cookies={COOKIE_NAME: cookie})
        assert resp.status_code == 201
        body = resp.json()
        assert body["utility_account_id"] == ua["id"]
        assert body["organization_id"] == org_id

        list_resp = await client.get(f"/tariffs?utility_account_id={ua['id']}",
                                      cookies={COOKIE_NAME: cookie})
    assert list_resp.status_code == 200
    assert any(t["id"] == body["id"] for t in list_resp.json())


@pytest.mark.asyncio
async def test_get_tariff_by_id(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Tariff Site 2 {uuid.uuid4()}",
                                                    "area_m2": 100}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "Concessionaria Z2",
            "account_number": f"ACC-{uuid.uuid4()}"}, cookies={COOKIE_NAME: cookie})).json()
        created = (await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "effective_from": "2026-01-01"},
            cookies={COOKIE_NAME: cookie})).json()

        resp = await client.get(f"/tariffs/{created['id']}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["id"] == created["id"]


@pytest.mark.asyncio
async def test_get_tariff_unknown_id_returns_404(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(f"/tariffs/{uuid.uuid4()}", cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_patch_tariff_closes_effective_to(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Tariff Site 3 {uuid.uuid4()}",
                                                    "area_m2": 100}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "Concessionaria Z3",
            "account_number": f"ACC-{uuid.uuid4()}"}, cookies={COOKIE_NAME: cookie})).json()
        created = (await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "effective_from": "2026-01-01"},
            cookies={COOKIE_NAME: cookie})).json()

        resp = await client.patch(f"/tariffs/{created['id']}",
                                   json={"effective_to": "2026-06-30"},
                                   cookies={COOKIE_NAME: cookie})
    assert resp.status_code == 200
    assert resp.json()["effective_to"] == "2026-06-30"


from app.models.organization import Organization
from app.models.role import Role
from app.models.permission import Permission
from app.models.role_permission import RolePermission


@pytest.mark.asyncio
async def test_get_tariff_from_another_org_returns_404(monkeypatch):
    cookie, _ = await _admin_cookie(monkeypatch)
    suffix = uuid.uuid4()

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        site = (await client.post("/sites", json={"name": f"Tariff Site 4 {suffix}",
                                                    "area_m2": 100}, cookies={COOKIE_NAME: cookie})).json()
        ua = (await client.post("/utility-accounts", json={
            "site_id": site["id"], "utility_provider_name": "Concessionaria Z4",
            "account_number": f"ACC-{suffix}"}, cookies={COOKIE_NAME: cookie})).json()
        created = (await client.post("/tariffs", json={
            "utility_account_id": ua["id"], "effective_from": "2026-01-01"},
            cookies={COOKIE_NAME: cookie})).json()

    async with AsyncSessionLocal() as session:
        org_b = Organization(name=f"Tariff Route Iso B {suffix}")
        session.add(org_b)
        await session.flush()
        role_b = Role(organization_id=org_b.id, name="tariff_role_b", is_system_role=False)
        session.add(role_b)
        await session.flush()
        tariffs_read = (await session.execute(
            select(Permission).where(Permission.code == "tariffs.read"))).scalar_one()
        session.add(RolePermission(role_id=role_b.id, permission_id=tariffs_read.id))
        user_b = User(email=f"tariff-iso-b-{suffix}@test.local")
        session.add(user_b)
        await session.flush()
        session.add(Membership(organization_id=org_b.id, user_id=user_b.id, role_id=role_b.id,
                                status="active"))
        await session.commit()

    fake = FakeRedis()
    monkeypatch.setattr(dependencies, "get_redis", lambda: fake)
    store = SessionStore(fake)
    session_id_b = await store.create({"user_id": str(user_b.id), "organization_id": str(org_b.id)})
    cookie_b = sign_session_id(session_id_b)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp_b = await client.get(f"/tariffs/{created['id']}", cookies={COOKIE_NAME: cookie_b})
    assert resp_b.status_code == 404
