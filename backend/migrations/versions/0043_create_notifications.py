"""create notifications"""
from alembic import op
import sqlalchemy as sa

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "notifications",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("users.id"), nullable=False),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("severity", sa.Text, nullable=False),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("related_entity_type", sa.Text, nullable=True),
        sa.Column("related_entity_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("channel", sa.Text, nullable=False, server_default="in_app"),
        sa.Column("status", sa.Text, nullable=False, server_default="sent"),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("escalated_to_user_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("type IN ('anomaly_alert','bill_due','action_plan_overdue',"
                            "'integration_down','system')", name="ck_notifications_type"),
        sa.CheckConstraint("severity IN ('info','warning','critical')",
                            name="ck_notifications_severity"),
        sa.CheckConstraint("channel IN ('in_app','email')", name="ck_notifications_channel"),
        sa.CheckConstraint("status IN ('pending','sent','acknowledged','escalated')",
                            name="ck_notifications_status"),
    )


def downgrade() -> None:
    op.drop_table("notifications")
