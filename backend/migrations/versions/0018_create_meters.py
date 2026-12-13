"""create meters"""
from alembic import op
import sqlalchemy as sa

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "meters",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("site_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("sites.id"), nullable=False),
        sa.Column("utility_account_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("utility_accounts.id"), nullable=True),
        sa.Column("integration_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("serial_number", sa.Text, nullable=False),
        sa.Column("meter_type", sa.Text, nullable=False, server_default="submeter"),
        sa.Column("unit", sa.Text, nullable=False, server_default="kWh"),
        sa.Column("status", sa.Text, nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("meter_type IN ('utility_billing','submeter','equipment')",
                            name="ck_meters_meter_type"),
        sa.CheckConstraint("unit IN ('kWh','kW','m3')", name="ck_meters_unit"),
    )


def downgrade() -> None:
    op.drop_table("meters")
