"""create meter_readings"""
from alembic import op
import sqlalchemy as sa

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "meter_readings",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("meter_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("meters.id"), nullable=False),
        sa.Column("ts", sa.DateTime(timezone=True), nullable=False),
        sa.Column("value", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit", sa.Text, nullable=False, server_default="kWh"),
        sa.Column("reading_type", sa.Text, nullable=False, server_default="interval"),
        sa.Column("quality", sa.Text, nullable=False, server_default="good"),
        sa.Column("data_source_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("data_sources.id"), nullable=True),
        sa.Column("ingestion_batch_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("ingestion_batches.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("reading_type IN ('interval','cumulative','demand')",
                            name="ck_meter_readings_reading_type"),
        sa.CheckConstraint("quality IN ('good','suspect','estimated')",
                            name="ck_meter_readings_quality"),
    )
    op.create_index("ix_meter_readings_meter_id_ts", "meter_readings", ["meter_id", "ts"])


def downgrade() -> None:
    op.drop_index("ix_meter_readings_meter_id_ts", table_name="meter_readings")
    op.drop_table("meter_readings")
