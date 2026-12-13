"""enable row-level security on utility_accounts"""
from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE utility_accounts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE utility_accounts FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY utility_accounts_isolation ON utility_accounts
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS utility_accounts_isolation ON utility_accounts")
    op.execute("ALTER TABLE utility_accounts DISABLE ROW LEVEL SECURITY")
