"""Opt-in round-robin assignment for new alerts."""
from alembic import op
import sqlalchemy as sa

revision = 'utmn_alert_assignment01'
down_revision = 'utmn_yuki_coverage01'
branch_labels = depends_on = None


def upgrade():
    op.execute("ALTER TABLE server_settings ADD COLUMN IF NOT EXISTS alert_assignment_users json NOT NULL DEFAULT '[]'")
    op.execute("ALTER TABLE server_settings ADD COLUMN IF NOT EXISTS alert_assignment_last_id bigint")
    columns = {c['name']: c for c in sa.inspect(op.get_bind()).get_columns('server_settings')}
    users = columns['alert_assignment_users']
    if str(users['type']) != 'JSON' or users['nullable']:
        raise RuntimeError('Expected server_settings.alert_assignment_users to be json NOT NULL')
    last = columns['alert_assignment_last_id']
    if not isinstance(last['type'], sa.BigInteger) or not last['nullable']:
        raise RuntimeError('Expected server_settings.alert_assignment_last_id to be nullable bigint')


def downgrade():
    op.drop_column('server_settings', 'alert_assignment_last_id')
    op.drop_column('server_settings', 'alert_assignment_users')
