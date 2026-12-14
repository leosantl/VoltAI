import uuid
from datetime import date, datetime
from decimal import Decimal
from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Numeric, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class EnergyBill(Base):
    __tablename__ = "energy_bills"
    __table_args__ = (
        CheckConstraint("total_amount >= 0", name="ck_energy_bills_total_amount_nonnegative"),
        CheckConstraint("total_consumption >= 0",
                         name="ck_energy_bills_total_consumption_nonnegative"),
        CheckConstraint(
            "status IN ('imported','under_review','audited','disputed','paid')",
            name="ck_energy_bills_status",
        ),
        CheckConstraint(
            "declared_tariff_modality IS NULL OR "
            "declared_tariff_modality IN ('convencional','branca','verde','azul')",
            name="ck_energy_bills_declared_tariff_modality",
        ),
        CheckConstraint("due_date IS NULL OR due_date >= issue_date",
                         name="ck_energy_bills_due_date_after_issue"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    utility_account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("utility_accounts.id"), nullable=False)
    ingestion_batch_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("ingestion_batches.id"), nullable=False)
    reference_month: Mapped[date] = mapped_column(Date, nullable=False)
    issue_date: Mapped[date] = mapped_column(Date, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    total_consumption: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit: Mapped[str] = mapped_column(nullable=False, server_default="kWh")
    declared_tariff_modality: Mapped[str | None] = mapped_column(nullable=True)
    tariff_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tariffs.id"), nullable=True)
    status: Mapped[str] = mapped_column(nullable=False, server_default="imported")
    source_file_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("files.id"), nullable=False)
    field_confidence: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    confirmed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
