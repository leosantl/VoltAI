"""create integrations"""
from alembic import op
import sqlalchemy as sa

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "integrations",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("type", sa.Text, nullable=False),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("config", sa.dialects.postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("credential_ref", sa.Text, nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default="inactive"),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("health_status", sa.Text, nullable=False, server_default="down"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("type IN ('modbus_tcp','mqtt')", name="ck_integrations_type"),
        sa.CheckConstraint("status IN ('active','inactive','error')", name="ck_integrations_status"),
        sa.CheckConstraint("health_status IN ('healthy','degraded','down')",
                            name="ck_integrations_health_status"),
    )


def downgrade() -> None:
    op.drop_table("integrations")
