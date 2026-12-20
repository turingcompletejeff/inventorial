"""furniture stands anywhere, not only on the grid's dots

Bucket x and y become floats, so furniture can sit between the dots. Rooms stay on whole cells.

Revision ID: c5a2e8f4d913
Revises: b9e3d5a7c104
Create Date: 2026-12-20 04:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c5a2e8f4d913'
down_revision = 'b9e3d5a7c104'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('buckets', schema=None) as batch_op:
        for name in ('x', 'y'):
            batch_op.alter_column(name, existing_type=sa.Integer(), type_=sa.Float(), existing_nullable=False)


def downgrade():
    # Furniture moves to the nearest dot
    with op.batch_alter_table('buckets', schema=None) as batch_op:
        for name in ('x', 'y'):
            batch_op.alter_column(name, existing_type=sa.Float(), type_=sa.Integer(), existing_nullable=False,
                                  postgresql_using=f'round({name})::integer')
