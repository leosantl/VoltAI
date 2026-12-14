"""enable row-level security on tariffs"""
from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE tariffs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tariffs FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY tariffs_isolation ON tariffs
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS tariffs_isolation ON tariffs")
    op.execute("ALTER TABLE tariffs DISABLE ROW LEVEL SECURITY")
