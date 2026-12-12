"""create role_permissions"""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "role_permissions",
        sa.Column("role_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("roles.id"), primary_key=True),
        sa.Column("permission_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("permissions.id"), primary_key=True),
    )


def downgrade() -> None:
    op.drop_table("role_permissions")
