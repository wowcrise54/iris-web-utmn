"""Keep collection counts as they were at assessment time."""
from alembic import op
import sqlalchemy as sa

revision = 'utmn_yuki_coverage01'
down_revision = 'utmn_alert_yuki01'
branch_labels = depends_on = None


def upgrade():
    op.add_column('alert_analysis', sa.Column('coverage', sa.JSON(), nullable=True))


def downgrade():
    op.drop_column('alert_analysis', 'coverage')
