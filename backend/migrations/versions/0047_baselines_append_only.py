"""make baselines append-only: revoke UPDATE/DELETE and add a trigger as defense-in-depth

Mirrors 0011_audit_logs_append_only.py exactly -- M6-1's own acceptance criterion ("baseline
versionada, nunca sobrescrita silenciosamente") is enforced at the database level, not just by
this codebase never calling UPDATE/DELETE on this table.
"""
from alembic import op

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None

TRIGGER_FN = """
CREATE OR REPLACE FUNCTION reject_baseline_mutation() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'baselines is append-only: % is not permitted', TG_OP;
END;
$$ LANGUAGE plpgsql;
"""


def upgrade() -> None:
    op.execute("REVOKE UPDATE, DELETE ON baselines FROM voltai_app")
    op.execute(TRIGGER_FN)
    op.execute("""
        CREATE TRIGGER baselines_no_update
        BEFORE UPDATE ON baselines
        FOR EACH ROW EXECUTE FUNCTION reject_baseline_mutation()
    """)
    op.execute("""
        CREATE TRIGGER baselines_no_delete
        BEFORE DELETE ON baselines
        FOR EACH ROW EXECUTE FUNCTION reject_baseline_mutation()
    """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS baselines_no_update ON baselines")
    op.execute("DROP TRIGGER IF EXISTS baselines_no_delete ON baselines")
    op.execute("DROP FUNCTION IF EXISTS reject_baseline_mutation")
    op.execute("GRANT UPDATE, DELETE ON baselines TO voltai_app")
