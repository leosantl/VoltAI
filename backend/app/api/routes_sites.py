import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.auth.dependencies import require_permission
from app.db import get_db_for_session
from app.models.site import Site

router = APIRouter(tags=["sites"])


class SiteWriteRequest(BaseModel):
    name: str
    region_id: uuid.UUID | None = None
    type: str = "other"
    address: str | None = None
    area_m2: float
    authorized_demand_kw: float | None = None
    status: str = "active"
    organization_id: uuid.UUID | None = None  # accepted but always ignored server-side

    @field_validator("area_m2")
    @classmethod
    def area_must_be_positive(cls, v: float) -> float:
        if v <= 0:
            raise ValueError("area_m2 must be > 0")
        return v

    @field_validator("authorized_demand_kw")
    @classmethod
    def demand_must_be_positive_when_present(cls, v: float | None) -> float | None:
        if v is not None and v <= 0:
            raise ValueError("authorized_demand_kw must be > 0 when informed")
        return v
