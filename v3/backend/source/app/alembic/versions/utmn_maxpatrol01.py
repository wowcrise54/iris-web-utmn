"""Persistent MaxPatrol polling and import state (no existing data changes)."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'utmn_maxpatrol01'
down_revision = 'utmn_card_appendix4'
branch_labels = None
depends_on = None


def upgrade():
    # Offline SQL is generated against the previous revision. Online,
    # post_init may already have created tables from the current models.
    inspector = None if op.get_context().as_sql else sa.inspect(op.get_bind())
    if inspector is None or not inspector.has_table('maxpatrol_poll_state'):
        op.create_table('maxpatrol_poll_state',
            sa.Column('source_key', sa.String(64), primary_key=True),
            sa.Column('last_poll', sa.DateTime(), nullable=False))
    if inspector is None or not inspector.has_table('maxpatrol_receipt'):
        op.create_table('maxpatrol_receipt',
            sa.Column('source_key', sa.String(64), primary_key=True),
            sa.Column('incident_id', sa.String(512), primary_key=True),
            sa.Column('alert_uuid', postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column('imported_at', sa.DateTime(), nullable=False))


def downgrade():
    op.drop_table('maxpatrol_receipt')
    op.drop_table('maxpatrol_poll_state')
