"""enable row-level security on sites"""
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE sites ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE sites FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY sites_isolation ON sites
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS sites_isolation ON sites")
    op.execute("ALTER TABLE sites DISABLE ROW LEVEL SECURITY")
