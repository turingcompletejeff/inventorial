"""add bucket style

Revision ID: f7c2a4e9b318
Revises: e3a91c7b5d20
Create Date: 2026-12-20 01:40:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'f7c2a4e9b318'
down_revision = 'e3a91c7b5d20'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('buckets', schema=None) as batch_op:
        batch_op.add_column(sa.Column('style', sa.String(length=20), nullable=False, server_default='stone'))


def downgrade():
    with op.batch_alter_table('buckets', schema=None) as batch_op:
        batch_op.drop_column('style')
