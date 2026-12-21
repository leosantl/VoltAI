import uuid
from fastapi import APIRouter, Cookie, Depends, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.cookies import COOKIE_NAME, unsign_session_id
from app.auth.dependencies import get_current_session
from app.auth.session import SessionStore
from app.core.redis import get_redis
from app.db import get_db_for_session
from app.models.action_plan import ActionPlan
from app.models.membership import Membership
from app.models.notification import Notification
from app.models.user import User

router = APIRouter(tags=["users"])

AUDIT_LOG_RETENTION_NOTE = (
    "Registros de auditoria (audit_logs) que mencionam este usuário são mantidos por obrigação "
    "legal/trilha de auditoria (LGPD art. 16) -- não são incluídos nesta exportação nem afetados "
    "pela exclusão de dados pessoais abaixo."
)
SCOPE_NOTE = (
    "Esta exportação cobre apenas dados visíveis na organização da sessão atual (limitação V1 -- "
    "não há seletor de organização nesta versão; ADR-0029)."
)


def _user_to_dict(user: User) -> dict:
    return {
        "id": str(user.id), "email": user.email, "full_name": user.full_name,
        "status": user.status, "mfa_enrolled": user.mfa_enrolled,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "created_at": user.created_at.isoformat(),
    }


@router.get("/users/me/personal-data-export")
async def export_my_personal_data(
    session: dict = Depends(get_current_session),
    db: AsyncSession = Depends(get_db_for_session),
):
    user_id = uuid.UUID(session["user_id"])
    organization_id = uuid.UUID(session["organization_id"])

    user = await db.get(User, user_id)
    membership = (await db.execute(select(Membership).where(
        Membership.user_id == user_id, Membership.organization_id == organization_id,
    ))).scalar_one_or_none()
    notifications = (await db.execute(select(Notification).where(
        Notification.user_id == user_id))).scalars().all()
    action_plans = (await db.execute(select(ActionPlan).where(
        ActionPlan.owner_user_id == user_id))).scalars().all()

    return {
        "profile": _user_to_dict(user),
        "membership": None if membership is None else {
            "organization_id": str(membership.organization_id),
            "status": membership.status,
            "joined_at": membership.joined_at.isoformat() if membership.joined_at else None,
        },
        "notifications": [
            {"id": str(n.id), "type": n.type, "severity": n.severity, "title": n.title,
             "status": n.status, "created_at": n.created_at.isoformat()}
            for n in notifications
        ],
        "action_plans_owned": [
            {"id": str(p.id), "title": p.title, "status": p.status,
             "due_date": p.due_date.isoformat()}
            for p in action_plans
        ],
        "note": AUDIT_LOG_RETENTION_NOTE,
        "scope_note": SCOPE_NOTE,
    }


@router.post("/users/me/personal-data-deletion")
async def delete_my_personal_data(
    response: Response,
    session: dict = Depends(get_current_session),
    voltai_session: str | None = Cookie(default=None, alias=COOKIE_NAME),
    db: AsyncSession = Depends(get_db_for_session),
):
    user_id = uuid.UUID(session["user_id"])
    organization_id = uuid.UUID(session["organization_id"])

    user = await db.get(User, user_id)
    user.email = f"deleted-user-{user.id}@voltai.invalid"
    user.full_name = None
    user.status = "inactive"

    memberships = (await db.execute(select(Membership).where(
        Membership.user_id == user_id, Membership.organization_id == organization_id,
    ))).scalars().all()
    for membership in memberships:
        membership.status = "inactive"
    await db.commit()

    session_id = unsign_session_id(voltai_session)
    store = SessionStore(get_redis())
    await store.delete(session_id)
    response.delete_cookie(COOKIE_NAME)

    return {"status": "anonymized", "user_id": str(user.id)}
