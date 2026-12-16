import uuid
from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Integration(Base):
    """M8-1/M8-2: a configured IoT connector. V1 restricts `type` to ('modbus_tcp','mqtt') --
    ADR-0020 -- even though data-model.md's own prose also lists bacnet/opc_ua/manufacturer_api/
    bms/ems as future values; those five are not even schema-only placeholders here (unlike
    baselines.method's IPMVP_B/C/D), they simply do not appear in this table's CHECK constraint at
    all. `credential_ref` is an opaque string -- never the secret itself (ADR-0020). Created with
    status='inactive' and health_status='down' (Assumption 3: no heartbeat has ever been observed,
    so 'healthy' would be an unearned claim)."""
    __tablename__ = "integrations"
    __table_args__ = (
        CheckConstraint("type IN ('modbus_tcp','mqtt')", name="ck_integrations_type"),
        CheckConstraint("status IN ('active','inactive','error')", name="ck_integrations_status"),
        CheckConstraint("health_status IN ('healthy','degraded','down')",
                         name="ck_integrations_health_status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    type: Mapped[str] = mapped_column(nullable=False)
    name: Mapped[str] = mapped_column(nullable=False)
    config: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    credential_ref: Mapped[str | None] = mapped_column(nullable=True)
    status: Mapped[str] = mapped_column(nullable=False, server_default="inactive")
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    health_status: Mapped[str] = mapped_column(nullable=False, server_default="down")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
