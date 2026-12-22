"""furniture can be flipped to face the other way

Revision ID: d8b4f6a1c237
Revises: c5a2e8f4d913
Create Date: 2026-12-22 21:50:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd8b4f6a1c237'
down_revision = 'c5a2e8f4d913'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('buckets', schema=None) as batch_op:
        batch_op.add_column(sa.Column('flipped', sa.Boolean(), server_default=sa.false(), nullable=False))


def downgrade():
    with op.batch_alter_table('buckets', schema=None) as batch_op:
        batch_op.drop_column('flipped')
