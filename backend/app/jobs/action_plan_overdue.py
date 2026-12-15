from datetime import date
from sqlalchemy import select
from app.db import tenant_scoped_session
from app.models.action_plan import ActionPlan
from app.models.notification import Notification

OVERDUE_NOTIFICATION_TYPE = "action_plan_overdue"


async def flag_overdue_action_plans_for_organization(organization_id: str) -> int:
    """M5-2's 'plano vencido sem atualização gera notificação automática': flags every
    `action_plans` row for this organization whose `due_date` has passed and whose `status` is
    still `planned`/`in_progress` (never already `overdue`/`completed`/`cancelled`), transitions
    each to `overdue`, and writes exactly one in-app `notifications` row addressed to its
    `owner_user_id`. Idempotent by construction (Assumption 6): once a plan's status is flipped
    to `overdue` inside this same run, it no longer matches this function's own WHERE clause on a
    later run, so no duplicate notification is ever possible without a separate existence check.
    Returns the number of plans flagged in this run."""
    today = date.today()
    flagged = 0
    async for session in tenant_scoped_session(organization_id):
        plans = (await session.execute(
            select(ActionPlan).where(
                ActionPlan.organization_id == organization_id,
                ActionPlan.status.in_(("planned", "in_progress")),
                ActionPlan.due_date < today,
            )
        )).scalars().all()
        for plan in plans:
            plan.status = "overdue"
            session.add(Notification(
                organization_id=plan.organization_id, user_id=plan.owner_user_id,
                type=OVERDUE_NOTIFICATION_TYPE, severity="warning",
                title="Plano de ação vencido",
                body=f"O plano de ação '{plan.title}' venceu em {plan.due_date.isoformat()} "
                     f"sem conclusão.",
                related_entity_type="action_plans", related_entity_id=plan.id,
                channel="in_app", status="sent",
            ))
            flagged += 1
        await session.commit()
    return flagged
