"""fix memberships RLS policy to guard against GUC empty-string reset"""
from alembic import op

revision = "0009a"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("DROP POLICY IF EXISTS memberships_isolation ON memberships")
    op.execute("""
        CREATE POLICY memberships_isolation ON memberships
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS memberships_isolation ON memberships")
    op.execute("""
        CREATE POLICY memberships_isolation ON memberships
        USING (organization_id = current_setting('app.current_org', true)::uuid)
    """)
