"""enable row-level security on recommendations"""
from alembic import op

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE recommendations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE recommendations FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY recommendations_isolation ON recommendations
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS recommendations_isolation ON recommendations")
    op.execute("ALTER TABLE recommendations DISABLE ROW LEVEL SECURITY")
