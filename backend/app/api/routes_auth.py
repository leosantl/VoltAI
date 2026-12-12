from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth import oidc
from app.auth.cookies import COOKIE_NAME, sign_session_id
from app.auth.session import SessionStore
from app.core.redis import get_redis
from app.db import get_db
from app.models.membership import Membership
from app.models.user import User

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    id_token: str


@router.post("/session")
async def login(payload: LoginRequest, response: Response, db: AsyncSession = Depends(get_db)):
    claims = oidc.validate_id_token(payload.id_token)
    if claims is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid id_token")

    email = claims.get("email")
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="unknown user")

    membership = (await db.execute(
        select(Membership).where(Membership.user_id == user.id, Membership.status == "active")
    )).scalars().first()
    if membership is None:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="no active organization membership")

    if user.auth_provider_subject is None:
        user.auth_provider_subject = claims.get("sub")
        await db.commit()

    store = SessionStore(get_redis())
    session_id = await store.create({
        "user_id": str(user.id),
        "organization_id": str(membership.organization_id),
    })
    response.set_cookie(COOKIE_NAME, sign_session_id(session_id), httponly=True, samesite="lax")
    return {"user_id": str(user.id), "organization_id": str(membership.organization_id)}
