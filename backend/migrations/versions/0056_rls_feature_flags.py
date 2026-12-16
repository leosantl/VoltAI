"""enable row-level security on feature_flags"""
from alembic import op

revision = "0056"
down_revision = "0055"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE feature_flags ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE feature_flags FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY feature_flags_isolation ON feature_flags
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS feature_flags_isolation ON feature_flags")
    op.execute("ALTER TABLE feature_flags DISABLE ROW LEVEL SECURITY")
