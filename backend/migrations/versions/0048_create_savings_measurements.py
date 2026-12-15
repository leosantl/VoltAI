"""create savings_measurements"""
from alembic import op
import sqlalchemy as sa

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "savings_measurements",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("action_plan_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("action_plans.id"), nullable=False),
        sa.Column("baseline_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("baselines.id"), nullable=False),
        sa.Column("method", sa.Text, nullable=False),
        sa.Column("period_start", sa.Date, nullable=False),
        sa.Column("period_end", sa.Date, nullable=False),
        sa.Column("baseline_consumption", sa.Numeric(14, 3), nullable=False),
        sa.Column("adjusted_baseline_consumption", sa.Numeric(14, 3), nullable=True),
        sa.Column("actual_consumption", sa.Numeric(14, 3), nullable=False),
        sa.Column("estimated_savings", sa.Numeric(14, 3), nullable=False),
        sa.Column("verified_savings", sa.Numeric(14, 3), nullable=True),
        sa.Column("savings_type", sa.Text, nullable=False, server_default="estimated"),
        sa.Column("adjustment_factors", sa.dialects.postgresql.JSONB, nullable=False,
                   server_default="{}"),
        sa.Column("evidence_file_ids",
                   sa.dialects.postgresql.ARRAY(sa.dialects.postgresql.UUID(as_uuid=True)),
                   nullable=False, server_default=sa.text("'{}'::uuid[]")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("method IN ('IPMVP_A','IPMVP_B','IPMVP_C','IPMVP_D')",
                            name="ck_savings_measurements_method"),
        sa.CheckConstraint("savings_type IN ('estimated','verified')",
                            name="ck_savings_measurements_savings_type"),
        sa.CheckConstraint("period_end > period_start",
                            name="ck_savings_measurements_period_range"),
        sa.CheckConstraint("baseline_consumption >= 0",
                            name="ck_savings_measurements_baseline_consumption_nonnegative"),
        sa.CheckConstraint("actual_consumption >= 0",
                            name="ck_savings_measurements_actual_consumption_nonnegative"),
    )


def downgrade() -> None:
    op.drop_table("savings_measurements")
