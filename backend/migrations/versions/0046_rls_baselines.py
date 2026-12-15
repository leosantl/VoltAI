"""enable row-level security on baselines"""
from alembic import op

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE baselines ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE baselines FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY baselines_isolation ON baselines
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS baselines_isolation ON baselines")
    op.execute("ALTER TABLE baselines DISABLE ROW LEVEL SECURITY")
