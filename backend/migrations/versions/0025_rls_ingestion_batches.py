"""enable row-level security on ingestion_batches"""
from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE ingestion_batches ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ingestion_batches FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY ingestion_batches_isolation ON ingestion_batches
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS ingestion_batches_isolation ON ingestion_batches")
    op.execute("ALTER TABLE ingestion_batches DISABLE ROW LEVEL SECURITY")
