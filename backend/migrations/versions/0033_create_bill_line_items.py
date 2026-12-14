# backend/migrations/versions/0033_create_bill_line_items.py
"""create bill_line_items"""
from alembic import op
import sqlalchemy as sa

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "bill_line_items",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("organizations.id"), nullable=False),
        sa.Column("energy_bill_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("energy_bills.id"), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("category", sa.Text, nullable=False, server_default="other"),
        sa.Column("quantity", sa.Numeric(14, 3), nullable=False),
        sa.Column("unit", sa.Text, nullable=True),
        sa.Column("unit_price", sa.Numeric(14, 4), nullable=False),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
        sa.CheckConstraint("category IN ('energy','demand','tax','fee','penalty','other')",
                            name="ck_bill_line_items_category"),
        sa.CheckConstraint("category NOT IN ('energy','demand') OR unit IS NOT NULL",
                            name="ck_bill_line_items_unit_required_for_quantities"),
    )


def downgrade() -> None:
    op.drop_table("bill_line_items")
