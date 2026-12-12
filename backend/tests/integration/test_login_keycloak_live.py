# backend/tests/integration/test_login_keycloak_live.py
"""Requires: docker compose up -d db redis keycloak api  (and migrations+seed applied)."""
import os
import httpx
import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("RUN_KEYCLOAK_INTEGRATION") != "1",
    reason="set RUN_KEYCLOAK_INTEGRATION=1 with keycloak+api running to run this test",
)


def test_direct_grant_login_then_healthz():
    token_resp = httpx.post(
        "http://localhost:8080/realms/voltai/protocol/openid-connect/token",
        data={
            "grant_type": "password",
            "client_id": "voltai-api",
            "client_secret": "dev-only-not-a-real-secret",
            "username": "admin@demo.voltai.local",
            "password": "DemoPassw0rd!",
            "scope": "openid",
        },
    )
    assert token_resp.status_code == 200, token_resp.text
    id_token = token_resp.json()["id_token"]

    client = httpx.Client(base_url="http://localhost:8000")
    login_resp = client.post("/auth/session", json={"id_token": id_token})
    assert login_resp.status_code == 200, login_resp.text

    healthz_resp = client.get("/healthz")
    assert healthz_resp.status_code == 200
