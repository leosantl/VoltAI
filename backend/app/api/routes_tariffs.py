import datetime
import uuid
from fastapi import APIRouter
from pydantic import BaseModel, model_validator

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
