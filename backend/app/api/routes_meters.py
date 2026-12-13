import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.meter import Meter

router = APIRouter(tags=["meters"])


class MeterWriteRequest(BaseModel):
    site_id: uuid.UUID
    serial_number: str
    utility_account_id: uuid.UUID | None = None
    meter_type: str = "submeter"
    unit: str = "kWh"
    status: str = "active"
    organization_id: uuid.UUID | None = None  # accepted but always ignored server-side
