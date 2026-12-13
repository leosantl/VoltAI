import uuid
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.utility_account import UtilityAccount

router = APIRouter(tags=["utility-accounts"])


class UtilityAccountWriteRequest(BaseModel):
    site_id: uuid.UUID
    utility_provider_name: str
    account_number: str
    commodity: str = "electricity"
    organization_id: uuid.UUID | None = None  # accepted but always ignored server-side


def _to_dict(ua: UtilityAccount) -> dict:
    return {
        "id": str(ua.id), "organization_id": str(ua.organization_id), "site_id": str(ua.site_id),
        "utility_provider_name": ua.utility_provider_name, "account_number": ua.account_number,
        "commodity": ua.commodity, "status": ua.status,
    }


@router.post("/utility-accounts", status_code=status.HTTP_201_CREATED)
async def create_utility_account(
    payload: UtilityAccountWriteRequest,
    session: dict = Depends(require_permission("sites.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    ua = UtilityAccount(organization_id=organization_id, site_id=payload.site_id,
                        utility_provider_name=payload.utility_provider_name,
                        account_number=payload.account_number, commodity=payload.commodity)
    db.add(ua)
    await db.commit()
    return _to_dict(ua)


@router.get("/utility-accounts")
async def list_utility_accounts(
    site_id: uuid.UUID | None = None,
    session: dict = Depends(require_permission("sites.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(UtilityAccount).where(UtilityAccount.organization_id == organization_id)
    if site_id is not None:
        query = query.where(UtilityAccount.site_id == site_id)
    rows = (await db.execute(query)).scalars().all()
    return [_to_dict(r) for r in rows]
