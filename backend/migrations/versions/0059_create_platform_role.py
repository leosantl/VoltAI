"""create narrowly-scoped voltai_platform BYPASSRLS role (ADR-0023, M10-3)"""
from alembic import op

revision = "0059"
down_revision = "0058"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'voltai_platform') THEN
            CREATE ROLE voltai_platform LOGIN PASSWORD 'voltai_platform' NOSUPERUSER BYPASSRLS;
          END IF;
        END $$;
    """)
    op.execute("GRANT USAGE ON SCHEMA public TO voltai_platform")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO voltai_platform")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO voltai_platform"
    )


def downgrade() -> None:
    op.execute("""
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'voltai_platform') THEN
            REASSIGN OWNED BY voltai_platform TO voltai;
            DROP OWNED BY voltai_platform;
          END IF;
        END $$;
    """)
    op.execute("DROP ROLE IF EXISTS voltai_platform")
