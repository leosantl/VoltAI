"""enable row-level security on forecasts"""
from alembic import op

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE forecasts ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE forecasts FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY forecasts_isolation ON forecasts
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS forecasts_isolation ON forecasts")
    op.execute("ALTER TABLE forecasts DISABLE ROW LEVEL SECURITY")
