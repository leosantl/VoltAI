"""enable row-level security on notification_preferences"""
from alembic import op

revision = "0054"
down_revision = "0053"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE notification_preferences ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE notification_preferences FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY notification_preferences_isolation ON notification_preferences
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS notification_preferences_isolation ON notification_preferences")
    op.execute("ALTER TABLE notification_preferences DISABLE ROW LEVEL SECURITY")
