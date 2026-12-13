"""enable row-level security on regions"""
from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE regions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE regions FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY regions_isolation ON regions
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS regions_isolation ON regions")
    op.execute("ALTER TABLE regions DISABLE ROW LEVEL SECURITY")
