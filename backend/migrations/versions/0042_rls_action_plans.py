"""enable row-level security on action_plans"""
from alembic import op

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE action_plans ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE action_plans FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY action_plans_isolation ON action_plans
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS action_plans_isolation ON action_plans")
    op.execute("ALTER TABLE action_plans DISABLE ROW LEVEL SECURITY")
