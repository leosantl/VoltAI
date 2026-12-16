import uuid
from datetime import datetime
from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base

MODULE_KEYS = (
    "m1_energy_monitor", "m2_bill_intelligence", "m3_anomaly_detection", "m4_forecast_engine",
    "m5_efficiency_manager", "m6_measurement_verification", "m7_executive_intelligence",
    "m8_iot_integration_hub", "m9_notification_center", "m10_administration_security",
)


class FeatureFlag(Base):
    """M10-4: per-organization module enablement (ADR-0022). Absence of a row for a given
    (organization_id, module_key) means ENABLED (fail-open) -- every pre-existing organization
    has zero rows here and must keep working exactly as before."""
    __tablename__ = "feature_flags"
    __table_args__ = (
        CheckConstraint("module_key IN (" + ",".join(f"'{k}'" for k in MODULE_KEYS) + ")",
                         name="ck_feature_flags_module_key"),
        UniqueConstraint("organization_id", "module_key", name="uq_feature_flags_org_module"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    module_key: Mapped[str] = mapped_column(nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
