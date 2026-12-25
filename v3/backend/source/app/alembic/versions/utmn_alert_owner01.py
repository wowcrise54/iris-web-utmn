"""Freeze the owner on the first closure or escalation, including batch escalation."""
from alembic import op
import sqlalchemy as sa

revision = 'utmn_alert_owner01'
down_revision = 'utmn_alert_completion01'
branch_labels = depends_on = None


def upgrade():
    # Historical owners cannot be inferred from mutable assignments. No cascading
    # foreign key: deleting an account must not erase or reassign its history.
    op.execute('ALTER TABLE alerts ADD COLUMN IF NOT EXISTS completion_owner_id bigint')
    op.create_index('ix_alerts_completion_owner_time', 'alerts',
                    ['completion_owner_id', 'closed_or_escalated_at'],
                    postgresql_where=sa.text('completion_owner_id IS NOT NULL'))
    op.execute("""
        CREATE FUNCTION iris_capture_completion_owner() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            NEW.completion_owner_id := NEW.alert_owner_id;
            RETURN NEW;
        END;
        $$
    """)
    # PostgreSQL orders BEFORE triggers by name. This runs after iris_alert_completion
    # and sees the timestamp it set, or the batch escalation's direct timestamp.
    op.execute("""
        CREATE TRIGGER iris_alert_completion_owner
        BEFORE UPDATE OF alert_status_id, closed_or_escalated_at ON alerts
        FOR EACH ROW WHEN (OLD.closed_or_escalated_at IS NULL AND NEW.closed_or_escalated_at IS NOT NULL)
        EXECUTE FUNCTION iris_capture_completion_owner()
    """)


def downgrade():
    op.execute('DROP TRIGGER iris_alert_completion_owner ON alerts')
    op.execute('DROP FUNCTION iris_capture_completion_owner()')
    op.drop_index('ix_alerts_completion_owner_time', table_name='alerts')
    op.drop_column('alerts', 'completion_owner_id')
