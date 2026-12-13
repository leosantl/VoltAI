import uuid
from datetime import datetime
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column
from app.models.base import Base


class UtilityAccount(Base):
    __tablename__ = "utility_accounts"
    __table_args__ = (
        CheckConstraint("commodity IN ('electricity','water','gas')",
                         name="ck_utility_accounts_commodity"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True,
                                           server_default=func.gen_random_uuid())
    organization_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organizations.id"), nullable=False)
    site_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id"), nullable=False)
    utility_provider_name: Mapped[str] = mapped_column(nullable=False)
    account_number: Mapped[str] = mapped_column(nullable=False)
    commodity: Mapped[str] = mapped_column(nullable=False, server_default="electricity")
    status: Mapped[str] = mapped_column(nullable=False, server_default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True),
                                                  server_default=func.now(),
                                                  onupdate=func.now(), nullable=False)
