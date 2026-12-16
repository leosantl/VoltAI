import uuid
from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.cookies import COOKIE_NAME, unsign_session_id
from app.auth.permissions import load_permission_codes
from app.auth.session import SessionStore
from app.core.redis import get_redis

# NOTE: `get_db_for_session` is imported lazily inside `require_permission`
# (not at module level) to avoid a circular import: app.db imports
# `get_current_session` from this module for its own `get_db_for_session`, so
# this module cannot import app.db at module load time.
#
# `require_permission`'s `_dependency` also takes `session` via
# `Depends(get_current_session)` directly, while `get_db_for_session` itself
# re-depends on `get_current_session` internally. FastAPI caches dependency
# results per-request (`use_cache=True` is the default for `Depends`), keyed
# by the dependency callable, so both resolve to the exact same
# `get_current_session()` call within one request — not a double read from
# Redis. Verified empirically (not just reasoned about) in
# tests/integration/test_require_permission.py::
# test_require_permission_reads_session_from_redis_only_once_per_request.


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


def require_permission(code: str):
    from app.db import get_db_for_session

    async def _dependency(
        session: dict = Depends(get_current_session),
        db: AsyncSession = Depends(get_db_for_session),
    ) -> dict:
        try:
            user_id = uuid.UUID(session["user_id"])
            organization_id = uuid.UUID(session["organization_id"])
        except (KeyError, ValueError):
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="no organization context")
        codes = await load_permission_codes(db, user_id, organization_id)
        if code not in codes:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=f"missing permission: {code}")
        return session
    return _dependency


def require_feature_enabled(module_key: str):
    """M10-4 (ADR-0022): defense-in-depth endpoint-level gate, composed alongside
    require_permission(...), never in place of it."""
    from app.db import get_db_for_session
    from app.tenancy.feature_flags import is_module_enabled

    async def _dependency(
        session: dict = Depends(get_current_session),
        db: AsyncSession = Depends(get_db_for_session),
    ) -> dict:
        organization_id = session.get("organization_id")
        enabled = await is_module_enabled(db, organization_id, module_key)
        if not enabled:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                                 detail=f"module disabled for this organization: {module_key}")
        return session
    return _dependency
