"""enable row-level security on meters"""
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE meters ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE meters FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY meters_isolation ON meters
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS meters_isolation ON meters")
    op.execute("ALTER TABLE meters DISABLE ROW LEVEL SECURITY")
