import time
from jose import jwt
from jose.backends.cryptography_backend import CryptographyRSAKey
from cryptography.hazmat.primitives.asymmetric import rsa
from app.auth import oidc


def _make_keypair_and_jwk():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        encoding=__import__("cryptography.hazmat.primitives.serialization", fromlist=["Encoding"]).Encoding.PEM,
        format=__import__("cryptography.hazmat.primitives.serialization", fromlist=["PrivateFormat"]).PrivateFormat.PKCS8,
        encryption_algorithm=__import__("cryptography.hazmat.primitives.serialization", fromlist=["NoEncryption"]).NoEncryption(),
    )
    jwk_key = CryptographyRSAKey(pem, algorithm="RS256")
    public_jwk = jwk_key.to_dict()
    public_jwk["kid"] = "test-key"
    return pem, public_jwk


def test_validate_token_accepts_well_formed_token(monkeypatch):
    pem, public_jwk = _make_keypair_and_jwk()
    monkeypatch.setattr(oidc, "_fetch_jwks", lambda: {"keys": [public_jwk]})
    token = jwt.encode(
        {"sub": "abc-123", "email": "admin@demo.voltai.local", "iss": oidc.settings.keycloak_issuer,
         "aud": oidc.settings.keycloak_client_id, "exp": int(time.time()) + 300},
        pem, algorithm="RS256", headers={"kid": "test-key"},
    )
    claims = oidc.validate_id_token(token)
    assert claims["email"] == "admin@demo.voltai.local"


def test_validate_token_rejects_expired_token(monkeypatch):
    pem, public_jwk = _make_keypair_and_jwk()
    monkeypatch.setattr(oidc, "_fetch_jwks", lambda: {"keys": [public_jwk]})
    token = jwt.encode(
        {"sub": "abc-123", "iss": oidc.settings.keycloak_issuer, "aud": oidc.settings.keycloak_client_id,
         "exp": int(time.time()) - 10},
        pem, algorithm="RS256", headers={"kid": "test-key"},
    )
    assert oidc.validate_id_token(token) is None
