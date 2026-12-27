"""Keep collection counts as they were at assessment time."""
from alembic import op
import sqlalchemy as sa

revision = 'utmn_yuki_coverage01'
down_revision = 'utmn_alert_yuki01'
branch_labels = depends_on = None


def upgrade():
    op.execute("ALTER TABLE alert_analysis ADD COLUMN IF NOT EXISTS coverage json")
    columns = sa.inspect(op.get_bind()).get_columns('alert_analysis')
    coverage = next(c for c in columns if c['name'] == 'coverage')
    if not isinstance(coverage['type'], sa.JSON) or not coverage['nullable']:
        raise RuntimeError('Expected alert_analysis.coverage to be nullable json')


def downgrade():
    op.drop_column('alert_analysis', 'coverage')
