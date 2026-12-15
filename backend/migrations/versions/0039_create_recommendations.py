"""create recommendations"""
from alembic import op
import sqlalchemy as sa

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "recommendations",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("site_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("anomaly_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("anomalies.id"), nullable=True),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("estimated_savings_amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("estimated_savings_kwh", sa.Numeric(14, 3), nullable=True),
        sa.Column("confidence", sa.Numeric(5, 4), nullable=False),
        sa.Column("priority_score", sa.Numeric(6, 3), nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="proposed"),
        sa.Column("owner_user_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("status IN ('proposed','approved','in_progress','done','rejected')",
                            name="ck_recommendations_status"),
        sa.CheckConstraint("confidence >= 0 AND confidence <= 1",
                            name="ck_recommendations_confidence_range"),
        sa.CheckConstraint("estimated_savings_amount >= 0",
                            name="ck_recommendations_savings_amount_non_negative"),
        sa.CheckConstraint("priority_score >= 0",
                            name="ck_recommendations_priority_score_non_negative"),
    )


def downgrade() -> None:
    op.drop_table("recommendations")
