"""Track the first human response only for alerts created after rollout."""
from alembic import op
import sqlalchemy as sa

revision = 'utmn_alert_first_response01'
down_revision = 'utmn_alert_assignment01'
branch_labels = depends_on = None


def upgrade():
    # An edit of a historical alert cannot establish when it was first handled.
    op.add_column('alerts', sa.Column('response_tracked', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.alter_column('alerts', 'response_tracked', server_default=sa.true())
    op.add_column('alerts', sa.Column('first_response_at', sa.DateTime()))
    op.create_index('ix_alerts_first_response_at', 'alerts', ['first_response_at'],
                    postgresql_where=sa.text('first_response_at IS NOT NULL'))


def downgrade():
    op.drop_index('ix_alerts_first_response_at', table_name='alerts')
    op.drop_column('alerts', 'first_response_at')
    op.drop_column('alerts', 'response_tracked')
