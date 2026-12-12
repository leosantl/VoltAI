"""create memberships"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "memberships",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("user_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("users.id"), nullable=False),
        sa.Column("role_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("roles.id"), nullable=False),
        sa.Column("status", sa.Text, nullable=False, server_default="invited"),
        sa.Column("invited_by_user_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("users.id")),
        sa.Column("joined_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.UniqueConstraint("organization_id", "user_id", name="uq_membership_org_user"),
    )


def downgrade() -> None:
    op.drop_table("memberships")
