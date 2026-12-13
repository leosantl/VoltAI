"""enable row-level security on data_sources"""
from alembic import op

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE data_sources ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE data_sources FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY data_sources_isolation ON data_sources
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS data_sources_isolation ON data_sources")
    op.execute("ALTER TABLE data_sources DISABLE ROW LEVEL SECURITY")
