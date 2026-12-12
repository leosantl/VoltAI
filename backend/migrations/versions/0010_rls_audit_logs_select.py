"""create audit_logs table with a SELECT isolation policy"""
from alembic import op
import sqlalchemy as sa

revision = "0010"
down_revision = "0009a"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "audit_logs",
        sa.Column("id", sa.dialects.postgresql.UUID(as_uuid=True), primary_key=True,
                   server_default=sa.text("gen_random_uuid()")),
        sa.Column("organization_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("user_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("action", sa.Text, nullable=False),
        sa.Column("entity_type", sa.Text, nullable=False),
        sa.Column("entity_id", sa.dialects.postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("before", sa.dialects.postgresql.JSONB, nullable=True),
        sa.Column("after", sa.dialects.postgresql.JSONB, nullable=True),
        sa.Column("ip_address", sa.Text, nullable=True),
        sa.Column("user_agent", sa.Text, nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                   server_default=sa.text("now()")),
    )
    op.execute("ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_logs FORCE ROW LEVEL SECURITY")
    op.execute("""
        CREATE POLICY audit_logs_select_isolation ON audit_logs
        FOR SELECT
        USING (
            organization_id IS NULL
            OR organization_id = NULLIF(current_setting('app.current_org', true), '')::uuid
        )
    """)
    # FOR SELECT policies only govern SELECT; with FORCE RLS and zero applicable
    # policies, INSERT defaults to deny. The append-only/immutability write policy
    # is deferred to Task 51, so allow inserts unrestricted for now.
    op.execute("""
        CREATE POLICY audit_logs_insert_unrestricted ON audit_logs
        FOR INSERT
        WITH CHECK (true)
    """)


def downgrade() -> None:
    op.drop_table("audit_logs")
