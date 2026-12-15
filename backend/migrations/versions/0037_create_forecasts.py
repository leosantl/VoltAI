"""create forecasts"""
from alembic import op
import sqlalchemy as sa

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "forecasts",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("site_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("metric", sa.Text, nullable=False),
        sa.Column("horizon", sa.Text, nullable=False),
        sa.Column("period_start", sa.Date, nullable=False),
        sa.Column("period_end", sa.Date, nullable=False),
        sa.Column("predicted_value", sa.Numeric(14, 3), nullable=False),
        sa.Column("confidence_low", sa.Numeric(14, 3), nullable=False),
        sa.Column("confidence_high", sa.Numeric(14, 3), nullable=False),
        sa.Column("methodology_version", sa.Text, nullable=False),
        sa.Column("scenario_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("metric IN ('consumption','cost','demand')", name="ck_forecasts_metric"),
        sa.CheckConstraint("horizon IN ('monthly','annual')", name="ck_forecasts_horizon"),
        sa.CheckConstraint("period_end >= period_start", name="ck_forecasts_period_range"),
        sa.CheckConstraint("confidence_high >= confidence_low",
                            name="ck_forecasts_confidence_range"),
    )
    op.create_index("ix_forecasts_scenario_id", "forecasts", ["scenario_id"])
    op.create_index("ix_forecasts_site_metric_horizon_period", "forecasts",
                     ["site_id", "metric", "horizon", "period_start"])


def downgrade() -> None:
    op.drop_index("ix_forecasts_site_metric_horizon_period", table_name="forecasts")
    op.drop_index("ix_forecasts_scenario_id", table_name="forecasts")
    op.drop_table("forecasts")
