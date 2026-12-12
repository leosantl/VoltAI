"""create least-privilege voltai_app role (ADR-0004: owner/superuser bypasses RLS silently)"""
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'voltai_app') THEN
            CREATE ROLE voltai_app LOGIN PASSWORD 'voltai_app' NOSUPERUSER NOBYPASSRLS;
          END IF;
        END $$;
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO voltai_app")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO voltai_app")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO voltai_app"
    )


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'voltai_app') THEN
            REASSIGN OWNED BY voltai_app TO voltai;
            DROP OWNED BY voltai_app;
          END IF;
        END $$;
    """)
    op.execute("DROP ROLE IF EXISTS voltai_app")
