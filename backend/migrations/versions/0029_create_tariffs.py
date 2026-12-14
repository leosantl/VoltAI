"""create tariffs"""
from alembic import op
import sqlalchemy as sa

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "tariffs",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("utility_account_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("utility_accounts.id"), nullable=False),
        sa.Column("modality", sa.Text, nullable=False, server_default="convencional"),
        sa.Column("effective_from", sa.Date, nullable=False),
        sa.Column("effective_to", sa.Date, nullable=True),
        sa.Column("rates", sa.dialects.postgresql.JSONB, nullable=False, server_default="{}"),
        sa.Column("source", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("modality IN ('convencional','branca','verde','azul')",
                            name="ck_tariffs_modality"),
        sa.CheckConstraint("effective_to IS NULL OR effective_to >= effective_from",
                            name="ck_tariffs_effective_range"),
    )


def downgrade() -> None:
    op.drop_table("tariffs")
