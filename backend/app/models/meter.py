import uuid
from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Meter(Base):
    __tablename__ = "meters"
    __table_args__ = (
        CheckConstraint("meter_type IN ('utility_billing','submeter','equipment')",
                         name="ck_meters_meter_type"),
        CheckConstraint("unit IN ('kWh','kW','m3')", name="ck_meters_unit"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    utility_account_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("utility_accounts.id"), nullable=True)
    # No FK yet: the `integrations` table doesn't exist until Fase 10 (IoT & Integration Hub).
    # Adding `ForeignKey("integrations.id")` later is an additive migration, not a breaking one.
    integration_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    serial_number: Mapped[str] = mapped_column(nullable=False)
    meter_type: Mapped[str] = mapped_column(nullable=False, server_default="submeter")
    unit: Mapped[str] = mapped_column(nullable=False, server_default="kWh")
    status: Mapped[str] = mapped_column(nullable=False, server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
