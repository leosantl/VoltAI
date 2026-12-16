"""create feature_flags"""
from alembic import op
import sqlalchemy as sa
from app.models.feature_flag import MODULE_KEYS

revision = "0055"
down_revision = "0054"
branch_labels = None
depends_on = None


def upgrade() -> None:
    module_key_check = "module_key IN (" + ",".join(f"'{k}'" for k in MODULE_KEYS) + ")"
    op.create_table(
        "feature_flags",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("module_key", sa.Text, nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False, server_default="true"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint(module_key_check, name="ck_feature_flags_module_key"),
        sa.UniqueConstraint("organization_id", "module_key", name="uq_feature_flags_org_module"),
    )


def downgrade() -> None:
    op.drop_table("feature_flags")
