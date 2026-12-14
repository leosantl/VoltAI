"""create energy_bills"""
from alembic import op
import sqlalchemy as sa

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "energy_bills",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("utility_account_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("utility_accounts.id"), nullable=False),
        sa.Column("ingestion_batch_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("ingestion_batches.id"), nullable=False),
        sa.Column("reference_month", sa.Date, nullable=False),
        sa.Column("issue_date", sa.Date, nullable=False),
        sa.Column("due_date", sa.Date, nullable=True),
        sa.Column("total_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("total_consumption", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit", sa.Text, nullable=False, server_default="kWh"),
        sa.Column("declared_tariff_modality", sa.Text, nullable=True),
        sa.Column("tariff_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("tariffs.id"), nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default="imported"),
        sa.Column("source_file_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("files.id"), nullable=False),
        sa.Column("field_confidence", sa.dialects.postgresql.JSONB, nullable=False,
                   server_default="{}"),
        sa.Column("confirmed_by_user_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("users.id"), nullable=True),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("total_amount >= 0", name="ck_energy_bills_total_amount_nonnegative"),
        sa.CheckConstraint("total_consumption >= 0",
                            name="ck_energy_bills_total_consumption_nonnegative"),
        sa.CheckConstraint("status IN ('imported','under_review','audited','disputed','paid')",
                            name="ck_energy_bills_status"),
        sa.CheckConstraint(
            "declared_tariff_modality IS NULL OR "
            "declared_tariff_modality IN ('convencional','branca','verde','azul')",
            name="ck_energy_bills_declared_tariff_modality",
        ),
        sa.CheckConstraint("due_date IS NULL OR due_date >= issue_date",
                            name="ck_energy_bills_due_date_after_issue"),
    )


def downgrade() -> None:
    op.drop_table("energy_bills")
