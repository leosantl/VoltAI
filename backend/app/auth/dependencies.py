from fastapi import Cookie, HTTPException, status
from app.auth.cookies import COOKIE_NAME, unsign_session_id
from app.auth.session import SessionStore
from app.core.redis import get_redis


async def get_current_session(
    voltai_session: str | None = Cookie(default=None, alias=COOKIE_NAME),
) -> dict:
    if voltai_session is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="not authenticated")
    session_id = unsign_session_id(voltai_session)
    if session_id is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid session")
    store = SessionStore(get_redis())
    data = await store.get(session_id)
    if data is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="session expired")
    return data
