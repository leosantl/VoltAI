import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.meter import Meter
from app.models.meter_reading import MeterReading
from app.models.site import Site

router = APIRouter(tags=["meters"])


class MeterWriteRequest(BaseModel):
    site_id: uuid.UUID
    serial_number: str
    utility_account_id: uuid.UUID | None = None
    meter_type: str = "submeter"
    unit: str = "kWh"
    status: str = "active"
    organization_id: uuid.UUID | None = None  # accepted but always ignored server-side


def _meter_to_dict(meter: Meter) -> dict:
    return {
        "id": str(meter.id), "organization_id": str(meter.organization_id),
        "site_id": str(meter.site_id),
        "utility_account_id": str(meter.utility_account_id) if meter.utility_account_id else None,
        "integration_id": str(meter.integration_id) if meter.integration_id else None,
        "serial_number": meter.serial_number, "meter_type": meter.meter_type,
        "unit": meter.unit, "status": meter.status,
    }


@router.post("/meters", status_code=status.HTTP_201_CREATED)
async def create_meter(
    payload: MeterWriteRequest,
    session: dict = Depends(require_permission("meters.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    site = (await db.execute(
        select(Site).where(Site.id == payload.site_id, Site.organization_id == organization_id)
    )).scalar_one_or_none()
    if site is None:
        raise HTTPException(status_code=404, detail="site not found")
    meter = Meter(
        organization_id=organization_id, site_id=payload.site_id,
        utility_account_id=payload.utility_account_id, serial_number=payload.serial_number,
        meter_type=payload.meter_type, unit=payload.unit, status=payload.status,
    )
    db.add(meter)
    await db.commit()
    return _meter_to_dict(meter)


@router.get("/meters")
async def list_meters(
    site_id: uuid.UUID | None = None,
    status_filter: str | None = None,
    session: dict = Depends(require_permission("meters.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    query = select(Meter).where(Meter.organization_id == organization_id)
    if site_id is not None:
        query = query.where(Meter.site_id == site_id)
    if status_filter is not None:
        query = query.where(Meter.status == status_filter)
    rows = (await db.execute(query)).scalars().all()
    return [_meter_to_dict(m) for m in rows]


@router.get("/meters/{meter_id}")
async def get_meter(
    meter_id: uuid.UUID,
    session: dict = Depends(require_permission("meters.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    meter = (await db.execute(
        select(Meter).where(Meter.id == meter_id, Meter.organization_id == organization_id)
    )).scalar_one_or_none()
    if meter is None:
        raise HTTPException(status_code=404, detail="meter not found")
    return _meter_to_dict(meter)


class MeterUpdateRequest(BaseModel):
    utility_account_id: uuid.UUID | None = None
    meter_type: str | None = None
    unit: str | None = None
    status: str | None = None


@router.patch("/meters/{meter_id}")
async def update_meter(
    meter_id: uuid.UUID,
    payload: MeterUpdateRequest,
    session: dict = Depends(require_permission("meters.write")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    meter = (await db.execute(
        select(Meter).where(Meter.id == meter_id, Meter.organization_id == organization_id)
    )).scalar_one_or_none()
    if meter is None:
        raise HTTPException(status_code=404, detail="meter not found")
    for field_name, value in payload.model_dump(exclude_unset=True).items():
        setattr(meter, field_name, value)
    await db.commit()
    return _meter_to_dict(meter)


@router.get("/meters/{meter_id}/readings")
async def list_meter_readings(
    meter_id: uuid.UUID,
    session: dict = Depends(require_permission("readings.read")),
    db: AsyncSession = Depends(get_db_for_session),
):
    organization_id = uuid.UUID(session["organization_id"])
    meter = (await db.execute(
        select(Meter).where(Meter.id == meter_id, Meter.organization_id == organization_id)
    )).scalar_one_or_none()
    if meter is None:
        raise HTTPException(status_code=404, detail="meter not found")
    rows = (await db.execute(
        select(MeterReading).where(MeterReading.meter_id == meter_id)
        .order_by(MeterReading.ts.desc()).limit(500)
    )).scalars().all()
    return [
        {"id": str(r.id), "ts": r.ts.isoformat(), "value": str(r.value), "unit": r.unit,
         "quality": r.quality}
        for r in rows
    ]
