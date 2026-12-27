"""Opt-in Yuki assessment queue and immutable completed runs."""
from alembic import op
import sqlalchemy as sa

revision = 'utmn_alert_yuki01'
down_revision = 'utmn_alert_ioc_cache01'
branch_labels = depends_on = None


def upgrade():
    # PostInit runs create_all before Alembic, even on existing databases.
    # An ORM-created table still needs the queue indexes and trigger.
    op.execute("ALTER TABLE server_settings ADD COLUMN IF NOT EXISTS chatbot_auto_alerts boolean NOT NULL DEFAULT false")
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    flag = next(c for c in inspector.get_columns('server_settings') if c['name'] == 'chatbot_auto_alerts')
    if not isinstance(flag['type'], sa.Boolean) or flag['nullable']:
        raise RuntimeError('Expected server_settings.chatbot_auto_alerts to be boolean NOT NULL')
    if inspector.has_table('alert_analysis'):
        required = {'id', 'alert_id', 'state', 'updated', 'model', 'tp', 'reason', 'tokens'}
        missing = required.difference(c['name'] for c in inspector.get_columns('alert_analysis'))
        if missing:
            raise RuntimeError(f'Incomplete alert_analysis table, missing {sorted(missing)}')
    else:
        op.create_table(
            'alert_analysis',
            sa.Column('id', sa.BigInteger(), primary_key=True),
            sa.Column('alert_id', sa.BigInteger(), sa.ForeignKey('alerts.alert_id', ondelete='CASCADE'), nullable=False),
            sa.Column('state', sa.String(16), nullable=False, server_default='queued'),
            sa.Column('updated', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
            sa.Column('model', sa.Text()), sa.Column('tp', sa.Integer()),
            sa.Column('reason', sa.Text()), sa.Column('tokens', sa.Integer()))
    op.execute("CREATE INDEX IF NOT EXISTS ix_alert_analysis_alert_id ON alert_analysis (alert_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_alert_analysis_updated ON alert_analysis (updated)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_alert_analysis_queue ON alert_analysis (state, id)")
    op.execute("""
    CREATE OR REPLACE FUNCTION enqueue_yuki_alert() RETURNS trigger LANGUAGE plpgsql AS $$
    BEGIN
        IF TG_OP = 'UPDATE' THEN
            IF NEW.alert_customer_id IS DISTINCT FROM OLD.alert_customer_id THEN
                DELETE FROM alert_analysis WHERE alert_id = NEW.alert_id;
                RETURN NEW;
            END IF;
            IF NEW.alert_source_content::jsonb IS NOT DISTINCT FROM OLD.alert_source_content::jsonb
               OR NOT EXISTS (SELECT FROM alert_analysis WHERE alert_id = NEW.alert_id)
               OR EXISTS (SELECT FROM alert_analysis WHERE alert_id = NEW.alert_id AND state = 'queued')
            THEN RETURN NEW; END IF;
        END IF;
        IF EXISTS (SELECT FROM server_settings WHERE chatbot_enabled AND chatbot_auto_alerts) THEN
            INSERT INTO alert_analysis(alert_id) VALUES (NEW.alert_id);
        END IF;
        RETURN NEW;
    END $$""")
    op.execute("""CREATE OR REPLACE TRIGGER yuki_on_alert AFTER INSERT OR UPDATE OF alert_source_content, alert_customer_id
                  ON alerts FOR EACH ROW EXECUTE FUNCTION enqueue_yuki_alert()""")


def downgrade():
    op.execute('DROP TRIGGER yuki_on_alert ON alerts')
    op.execute('DROP FUNCTION enqueue_yuki_alert()')
    op.drop_table('alert_analysis')
    op.drop_column('server_settings', 'chatbot_auto_alerts')
