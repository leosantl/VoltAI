from jose import jwt, JWTError
import httpx
from app.config import settings


def _fetch_jwks() -> dict:
    resp = httpx.get(f"{settings.keycloak_issuer}/protocol/openid-connect/certs", timeout=5.0)
    resp.raise_for_status()
    return resp.json()


def validate_id_token(token: str) -> dict | None:
    try:
        jwks = _fetch_jwks()
        unverified_header = jwt.get_unverified_header(token)
        key = next(k for k in jwks["keys"] if k["kid"] == unverified_header["kid"])
        claims = jwt.decode(
            token, key, algorithms=["RS256"],
            audience=settings.keycloak_client_id, issuer=settings.keycloak_issuer,
        )
        return claims
    except (JWTError, StopIteration, KeyError):
        return None
