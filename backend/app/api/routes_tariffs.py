import datetime
import uuid
from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, model_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.tariff import Tariff

router = APIRouter(tags=["tariffs"])


class TariffWriteRequest(BaseModel):
    utility_account_id: uuid.UUID
    modality: str = "convencional"
    effective_from: datetime.date
    effective_to: datetime.date | None = None
    rates: dict = {}
    source: str | None = None
    organization_id: uuid.UUID | None = None  # accepted but always ignored server-side

    @model_validator(mode="after")
    def effective_to_not_before_effective_from(self) -> "TariffWriteRequest":
        if self.effective_to is not None and self.effective_to < self.effective_from:
            raise ValueError("effective_to must not precede effective_from")
        return self


def _tariff_to_dict(tariff: Tariff) -> dict:
    return {
        "id": str(tariff.id), "organization_id": str(tariff.organization_id),
        "utility_account_id": str(tariff.utility_account_id), "modality": tariff.modality,
        "effective_from": tariff.effective_from.isoformat(),
        "effective_to": tariff.effective_to.isoformat() if tariff.effective_to else None,
        "rates": tariff.rates, "source": tariff.source,
    }


@router.post("/tariffs", status_code=status.HTTP_201_CREATED)
async def create_tariff(
    payload: TariffWriteRequest,
    session: dict = Depends(require_permission("tariffs.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    tariff = Tariff(
        organization_id=organization_id, utility_account_id=payload.utility_account_id,
        modality=payload.modality, effective_from=payload.effective_from,
        effective_to=payload.effective_to, rates=payload.rates, source=payload.source,
    )
    db.add(tariff)
    await db.commit()
    return _tariff_to_dict(tariff)


@router.get("/tariffs")
async def list_tariffs(
    utility_account_id: uuid.UUID | None = None,
    session: dict = Depends(require_permission("tariffs.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(Tariff).where(Tariff.organization_id == organization_id)
    if utility_account_id is not None:
        query = query.where(Tariff.utility_account_id == utility_account_id)
    rows = (await db.execute(query)).scalars().all()
    return [_tariff_to_dict(t) for t in rows]


from fastapi import HTTPException


@router.get("/tariffs/{tariff_id}")
async def get_tariff(
    tariff_id: uuid.UUID,
    session: dict = Depends(require_permission("tariffs.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    tariff = (await db.execute(
        select(Tariff).where(Tariff.id == tariff_id, Tariff.organization_id == organization_id)
    )).scalar_one_or_none()
    if tariff is None:
        raise HTTPException(status_code=404, detail="tariff not found")
    return _tariff_to_dict(tariff)


class TariffUpdateRequest(BaseModel):
    modality: str | None = None
    effective_to: datetime.date | None = None
    rates: dict | None = None
    source: str | None = None


@router.patch("/tariffs/{tariff_id}")
async def update_tariff(
    tariff_id: uuid.UUID,
    payload: TariffUpdateRequest,
    session: dict = Depends(require_permission("tariffs.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    tariff = (await db.execute(
        select(Tariff).where(Tariff.id == tariff_id, Tariff.organization_id == organization_id)
    )).scalar_one_or_none()
    if tariff is None:
        raise HTTPException(status_code=404, detail="tariff not found")
    for field_name, value in payload.model_dump(exclude_unset=True).items():
        setattr(tariff, field_name, value)
    await db.commit()
    return _tariff_to_dict(tariff)
