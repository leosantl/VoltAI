"""add organizations.retention_policy and organizations.is_platform (additive)"""
from alembic import op
import sqlalchemy as sa

revision = "0058"
down_revision = "0057"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("organizations", sa.Column(
        "retention_policy", sa.dialects.postgresql.JSONB, nullable=False, server_default="{}"))
    op.add_column("organizations", sa.Column(
        "is_platform", sa.Boolean, nullable=False, server_default="false"))


def downgrade() -> None:
    op.drop_column("organizations", "is_platform")
    op.drop_column("organizations", "retention_policy")
