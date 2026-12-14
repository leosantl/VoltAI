"""add files.ingestion_batch_id (ERD: ingestion_batches attaches files)"""
from alembic import op
import sqlalchemy as sa

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "files",
        sa.Column("ingestion_batch_id", sa.dialects.postgresql.UUID(as_uuid=True),
                   sa.ForeignKey("ingestion_batches.id"), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("files", "ingestion_batch_id")
