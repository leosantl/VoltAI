"""enable row-level security on anomalies"""
from alembic import op

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE anomalies ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE anomalies FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY anomalies_isolation ON anomalies
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS anomalies_isolation ON anomalies")
    op.execute("ALTER TABLE anomalies DISABLE ROW LEVEL SECURITY")
