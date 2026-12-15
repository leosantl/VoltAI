"""create baselines"""
from alembic import op
import sqlalchemy as sa

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "baselines",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("site_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("action_plan_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("action_plans.id"), nullable=False),
        sa.Column("method", sa.Text, nullable=False, server_default="IPMVP_A"),
        sa.Column("period_start", sa.Date, nullable=False),
        sa.Column("period_end", sa.Date, nullable=False),
        sa.Column("baseline_consumption", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit", sa.Text, nullable=False, server_default="kWh"),
        sa.Column("computed_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("method IN ('IPMVP_A','IPMVP_B','IPMVP_C','IPMVP_D')",
                            name="ck_baselines_method"),
        sa.CheckConstraint("period_end > period_start", name="ck_baselines_period_range"),
        sa.CheckConstraint("baseline_consumption >= 0",
                            name="ck_baselines_baseline_consumption_nonnegative"),
    )


def downgrade() -> None:
    op.drop_table("baselines")
