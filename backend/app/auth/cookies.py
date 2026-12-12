from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from app.config import settings

COOKIE_NAME = "voltai_session"


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(settings.session_secret, salt="voltai-session")


def sign_session_id(session_id: str) -> str:
    return _serializer().dumps(session_id)


def unsign_session_id(cookie_value: str) -> str | None:
    try:
        return _serializer().loads(cookie_value, max_age=settings.session_ttl_seconds)
    except (BadSignature, SignatureExpired):
        return None
