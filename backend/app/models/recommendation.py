import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Numeric, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class Recommendation(Base):
    __tablename__ = "recommendations"
    __table_args__ = (
        CheckConstraint("status IN ('proposed','approved','in_progress','done','rejected')",
                         name="ck_recommendations_status"),
        CheckConstraint("confidence >= 0 AND confidence <= 1",
                         name="ck_recommendations_confidence_range"),
        CheckConstraint("estimated_savings_amount >= 0",
                         name="ck_recommendations_savings_amount_non_negative"),
        CheckConstraint("priority_score >= 0", name="ck_recommendations_priority_score_non_negative"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    anomaly_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("anomalies.id"), nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    estimated_savings_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    estimated_savings_kwh: Mapped[Decimal | None] = mapped_column(Numeric(14, 3), nullable=True)
    confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    priority_score: Mapped[Decimal] = mapped_column(Numeric(6, 3), nullable=False)
    status: Mapped[str] = mapped_column(nullable=False, server_default="proposed")
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
