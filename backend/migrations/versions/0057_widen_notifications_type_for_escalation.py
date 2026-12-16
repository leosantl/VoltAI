"""widen notifications.type to additionally allow 'escalation' (M9-2)"""
from alembic import op

revision = "0057"
down_revision = "0056"
branch_labels = None
depends_on = None

OLD_TYPES = "'anomaly_alert','bill_due','action_plan_overdue','integration_down','system'"
NEW_TYPES = OLD_TYPES + ",'escalation'"


def upgrade() -> None:
    op.execute("ALTER TABLE notifications DROP CONSTRAINT ck_notifications_type")
    op.execute(f"ALTER TABLE notifications ADD CONSTRAINT ck_notifications_type "
               f"CHECK (type IN ({NEW_TYPES}))")


def downgrade() -> None:
    op.execute("ALTER TABLE notifications DROP CONSTRAINT ck_notifications_type")
    op.execute(f"ALTER TABLE notifications ADD CONSTRAINT ck_notifications_type "
               f"CHECK (type IN ({OLD_TYPES}))")
