"""add icons for containers and items

Revision ID: a4d81e6c2f95
Revises: f7c2a4e9b318
Create Date: 2026-12-20 02:20:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a4d81e6c2f95'
down_revision = 'f7c2a4e9b318'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('buckets', schema=None) as batch_op:
        batch_op.add_column(sa.Column('icon', sa.String(length=200), nullable=True))
    with op.batch_alter_table('listings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('icon', sa.String(length=200), nullable=True))


def downgrade():
    with op.batch_alter_table('listings', schema=None) as batch_op:
        batch_op.drop_column('icon')
    with op.batch_alter_table('buckets', schema=None) as batch_op:
        batch_op.drop_column('icon')
