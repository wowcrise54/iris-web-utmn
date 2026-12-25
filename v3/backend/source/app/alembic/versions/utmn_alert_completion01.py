"""Measure the first closure or escalation separately from any earlier analyst activity."""
from alembic import op
import sqlalchemy as sa

revision = 'utmn_alert_completion01'
down_revision = 'utmn_alert_first_response01'
branch_labels = depends_on = None


def upgrade():
    # Keep historical first_response_at values intact. They cannot establish
    # a closure time. Fresh databases may already have the new ORM column.
    op.execute('ALTER TABLE alerts ADD COLUMN IF NOT EXISTS closed_or_escalated_at timestamp')
    op.create_index('ix_alerts_closed_or_escalated_at', 'alerts', ['closed_or_escalated_at'],
                    postgresql_where=sa.text('closed_or_escalated_at IS NOT NULL'))
    # Includes bulk SQL, case/cluster propagation and connector-driven closure.
    op.execute("""
        CREATE FUNCTION iris_stamp_alert_completion() RETURNS trigger
        LANGUAGE plpgsql AS $$
        BEGIN
            IF EXISTS (SELECT 1 FROM alert_status WHERE status_id = NEW.alert_status_id
                       AND status_name IN ('Closed', 'Escalated')) THEN
                NEW.closed_or_escalated_at := timezone('UTC', statement_timestamp());
            END IF;
            RETURN NEW;
        END;
        $$
    """)
    op.execute("""
        CREATE TRIGGER iris_alert_completion BEFORE UPDATE OF alert_status_id ON alerts
        FOR EACH ROW WHEN (OLD.closed_or_escalated_at IS NULL
                           AND OLD.alert_status_id IS DISTINCT FROM NEW.alert_status_id)
        EXECUTE FUNCTION iris_stamp_alert_completion()
    """)


def downgrade():
    op.execute('DROP TRIGGER iris_alert_completion ON alerts')
    op.execute('DROP FUNCTION iris_stamp_alert_completion()')
    op.drop_index('ix_alerts_closed_or_escalated_at', table_name='alerts')
    op.drop_column('alerts', 'closed_or_escalated_at')
