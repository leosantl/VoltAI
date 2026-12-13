"""create data_sources"""
from alembic import op
import sqlalchemy as sa

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "data_sources",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("type", sa.Text, nullable=False, server_default="manual_upload"),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("integration_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("type IN ('manual_upload','spreadsheet','iot_connector','api')",
                            name="ck_data_sources_type"),
    )


def downgrade() -> None:
    op.drop_table("data_sources")
