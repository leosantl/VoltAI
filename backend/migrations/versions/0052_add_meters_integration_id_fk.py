"""add FK meters.integration_id -> integrations.id (additive, non-breaking -- see
app/models/meter.py's own Fase 3 comment, which predicted exactly this migration)"""
from alembic import op

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_foreign_key(
        "fk_meters_integration_id", "meters", "integrations", ["integration_id"], ["id"])


def downgrade() -> None:
    op.drop_constraint("fk_meters_integration_id", "meters", type_="foreignkey")
