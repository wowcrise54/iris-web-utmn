"""Opt-in round-robin assignment for new alerts."""
from alembic import op
import sqlalchemy as sa

revision = 'utmn_alert_assignment01'
down_revision = 'utmn_yuki_coverage01'
branch_labels = depends_on = None


def upgrade():
    op.add_column('server_settings', sa.Column('alert_assignment_users', sa.JSON(),
                                               nullable=False, server_default='[]'))
    op.add_column('server_settings', sa.Column('alert_assignment_last_id', sa.BigInteger()))


def downgrade():
    op.drop_column('server_settings', 'alert_assignment_last_id')
    op.drop_column('server_settings', 'alert_assignment_users')
