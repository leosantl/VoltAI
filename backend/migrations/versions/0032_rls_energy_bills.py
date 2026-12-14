"""enable row-level security on energy_bills"""
from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE energy_bills ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE energy_bills FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY energy_bills_isolation ON energy_bills
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS energy_bills_isolation ON energy_bills")
    op.execute("ALTER TABLE energy_bills DISABLE ROW LEVEL SECURITY")
