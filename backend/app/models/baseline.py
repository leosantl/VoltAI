import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Numeric, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Baseline(Base):
    """M6-1: a versioned energy baseline for one action_plan. Append-only by design (Assumption
    3) -- there is deliberately no `updated_at` column, and migration 0047 additionally REVOKEs
    UPDATE/DELETE at the database level, mirroring 0011_audit_logs_append_only.py exactly. A new
    baseline for the same action_plan is always a new INSERT (see routes_measurements.py's
    create_baseline, Task 18), never a mutation of an existing row."""

    __tablename__ = "baselines"
    __table_args__ = (
        CheckConstraint("method IN ('IPMVP_A','IPMVP_B','IPMVP_C','IPMVP_D')",
                         name="ck_baselines_method"),
        CheckConstraint("period_end > period_start", name="ck_baselines_period_range"),
        CheckConstraint("baseline_consumption >= 0",
                         name="ck_baselines_baseline_consumption_nonnegative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    action_plan_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("action_plans.id"), nullable=False)
    method: Mapped[str] = mapped_column(nullable=False, server_default="IPMVP_A")
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    baseline_consumption: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit: Mapped[str] = mapped_column(nullable=False, server_default="kWh")
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                    server_default=func.now(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
