import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Numeric, func, text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class SavingsMeasurement(Base):
    """M6-3: one row per action_plan's measurement, created `estimated` (Task 22) and updated in
    place to `verified` by the periodic job (Task 15) once enough time has passed -- never a
    second row for the same measurement (see this plan's Assumption 9). `estimated_savings`/
    `verified_savings` are never clamped at zero: a consumption increase after an intervention is
    reported as a negative number, not hidden."""

    __tablename__ = "savings_measurements"
    __table_args__ = (
        CheckConstraint("method IN ('IPMVP_A','IPMVP_B','IPMVP_C','IPMVP_D')",
                         name="ck_savings_measurements_method"),
        CheckConstraint("savings_type IN ('estimated','verified')",
                         name="ck_savings_measurements_savings_type"),
        CheckConstraint("period_end > period_start", name="ck_savings_measurements_period_range"),
        CheckConstraint("baseline_consumption >= 0",
                         name="ck_savings_measurements_baseline_consumption_nonnegative"),
        CheckConstraint("actual_consumption >= 0",
                         name="ck_savings_measurements_actual_consumption_nonnegative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    action_plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("action_plans.id"), nullable=False)
    baseline_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("baselines.id"), nullable=False)
    method: Mapped[str] = mapped_column(nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    baseline_consumption: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    adjusted_baseline_consumption: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 3), nullable=True)
    actual_consumption: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    estimated_savings: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    verified_savings: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    savings_type: Mapped[str] = mapped_column(nullable=False, server_default="estimated")
    adjustment_factors: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    evidence_file_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, server_default=text("'{}'::uuid[]"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
