"""enable row-level security on savings_measurements"""
from alembic import op

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE savings_measurements ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE savings_measurements FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY savings_measurements_isolation ON savings_measurements
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS savings_measurements_isolation ON savings_measurements")
    op.execute("ALTER TABLE savings_measurements DISABLE ROW LEVEL SECURITY")
