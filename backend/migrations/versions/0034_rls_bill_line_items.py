"""enable row-level security on bill_line_items"""
from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE bill_line_items ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE bill_line_items FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY bill_line_items_isolation ON bill_line_items
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS bill_line_items_isolation ON bill_line_items")
    op.execute("ALTER TABLE bill_line_items DISABLE ROW LEVEL SECURITY")
