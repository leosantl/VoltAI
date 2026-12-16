"""enable row-level security on integrations"""
from alembic import op

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE integrations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE integrations FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY integrations_isolation ON integrations
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS integrations_isolation ON integrations")
    op.execute("ALTER TABLE integrations DISABLE ROW LEVEL SECURITY")
