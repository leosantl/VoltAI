"""create anomalies"""
from alembic import op
import sqlalchemy as sa

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "anomalies",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("site_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("meter_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("meters.id"), nullable=True),
        sa.Column("detected_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("period_start", sa.Date, nullable=False),
        sa.Column("period_end", sa.Date, nullable=False),
        sa.Column("anomaly_type", sa.Text, nullable=False),
        sa.Column("severity", sa.Text, nullable=False),
        sa.Column("estimated_impact_amount", sa.Numeric(14, 2), nullable=True),
        sa.Column("confidence", sa.Numeric(5, 4), nullable=False),
        sa.Column("methodology_version", sa.Text, nullable=False),
        sa.Column("assumptions", sa.dialects.postgresql.JSONB, nullable=False,
                   server_default="{}"),
        sa.Column("data_source_ids",
                   sa.dialects.postgresql.ARRAY(sa.dialects.postgresql.UUID(as_uuid=True)),
                   nullable=False, server_default=sa.text("'{}'::uuid[]")),
        sa.Column("status", sa.Text, nullable=False, server_default="open"),
        sa.Column("explanation_text", sa.Text, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("anomaly_type IN ('spike','night_consumption','drift',"
                            "'cross_site_deviation')", name="ck_anomalies_anomaly_type"),
        sa.CheckConstraint("severity IN ('low','medium','high','critical')",
                            name="ck_anomalies_severity"),
        sa.CheckConstraint("status IN ('open','investigating','resolved','dismissed')",
                            name="ck_anomalies_status"),
        sa.CheckConstraint("period_end >= period_start", name="ck_anomalies_period_range"),
        sa.CheckConstraint("confidence >= 0 AND confidence <= 1",
                            name="ck_anomalies_confidence_range"),
    )


def downgrade() -> None:
    op.drop_table("anomalies")
