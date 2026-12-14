"""enable row-level security on meter_readings"""
from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE meter_readings ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE meter_readings FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY meter_readings_isolation ON meter_readings
        USING (organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid)
    """)


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS meter_readings_isolation ON meter_readings")
    op.execute("ALTER TABLE meter_readings DISABLE ROW LEVEL SECURITY")
