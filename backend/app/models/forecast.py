import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, Numeric, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Forecast(Base):
    __tablename__ = "forecasts"
    __table_args__ = (
        CheckConstraint("metric IN ('consumption','cost','demand')", name="ck_forecasts_metric"),
        CheckConstraint("horizon IN ('monthly','annual')", name="ck_forecasts_horizon"),
        CheckConstraint("period_end >= period_start", name="ck_forecasts_period_range"),
        CheckConstraint("confidence_high >= confidence_low", name="ck_forecasts_confidence_range"),
        Index("ix_forecasts_scenario_id", "scenario_id"),
        Index("ix_forecasts_site_metric_horizon_period", "site_id", "metric", "horizon",
              "period_start"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    metric: Mapped[str] = mapped_column(nullable=False)
    horizon: Mapped[str] = mapped_column(nullable=False)
    period_start: Mapped[date] = mapped_column(Date, nullable=False)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    predicted_value: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    confidence_low: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    confidence_high: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    methodology_version: Mapped[str] = mapped_column(nullable=False)
    # No FK to a "scenarios" table: it doesn't exist. A scenario is just the set of rows sharing
    # one non-null scenario_id (data-model.md line 162). No partial-unique constraint either: many
    # rows legitimately share one scenario_id (one per period/metric from a single simulation run).
    scenario_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False,
                                                     server_default=func.now())
