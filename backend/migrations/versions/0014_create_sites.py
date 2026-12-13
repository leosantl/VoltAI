"""create sites"""
from alembic import op
import sqlalchemy as sa

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "sites",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("region_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("regions.id"), nullable=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("type", sa.Text, nullable=False, server_default="other"),
        sa.Column("address", sa.Text, nullable=True),
        sa.Column("area_m2", sa.Numeric(10, 2), nullable=False),
        sa.Column("occupancy_profile", sa.dialects.postgresql.JSONB, nullable=True),
        sa.Column("operating_hours", sa.dialects.postgresql.JSONB, nullable=True),
        sa.Column("status", sa.Text, nullable=False, server_default="active"),
        sa.Column("authorized_demand_kw", sa.Numeric(10, 3), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("area_m2 > 0", name="ck_sites_area_m2_positive"),
        sa.CheckConstraint(
            "authorized_demand_kw IS NULL OR authorized_demand_kw > 0",
            name="ck_sites_authorized_demand_kw_positive",
        ),
    )


def downgrade() -> None:
    op.drop_table("sites")
