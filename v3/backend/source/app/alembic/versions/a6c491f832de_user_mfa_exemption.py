"""Default every existing and new account to the server MFA policy."""

from alembic import op
import sqlalchemy as sa

from app.alembic.alembic_utils import _table_has_column

revision = 'a6c491f832de'
down_revision = '01e702e6c795'
branch_labels = None
depends_on = None


def upgrade():
    if not _table_has_column('user', 'mfa_exempt'):
        op.add_column('user', sa.Column('mfa_exempt', sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    if _table_has_column('user', 'mfa_exempt'):
        op.drop_column('user', 'mfa_exempt')
