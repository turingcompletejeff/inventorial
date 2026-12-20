"""rooms with walls, floors and furniture

Buckets get a kind: room, furniture or container. Rooms pick a wall and a floor, and furniture has a
picture from static/img/inventory-UI/household_decor. Spaces drawn inside a room become furniture that
holds things, with a picture guessed from the label, and anything inside those becomes a container.

Grid cells grow from 20 to 32 screen pixels, one wall or floor tile each, so rooms and the users' grid
sizes are scaled by 20/32 to look the same size as before. Rooms that touched still touch, and rooms
apart don't overlap.

Revision ID: b9e3d5a7c104
Revises: a4d81e6c2f95
Create Date: 2026-12-20 12:00:00.000000

"""
import math
import os
import struct

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b9e3d5a7c104'
down_revision = 'a4d81e6c2f95'
branch_labels = None
depends_on = None

DECOR = os.path.join(os.path.dirname(__file__), '..', '..', 'app', 'static', 'img', 'inventory-UI', 'household_decor')
# A picture for each space, by the first word found in its label. Anything else is a cabinet.
SPRITES = [
    (('desk', 'workbench'), 'electronics/01_computer_desk.png'),
    (('fridge', 'refrigerator', 'freezer'), 'kitchen_dining/01_refrigerator_top_freezer.png'),
    (('pantry',), 'kitchen_dining/09_tall_pantry_cabinet.png'),
    (('cupboard',), 'kitchen_dining/08_wall_cupboard.png'),
    (('island', 'counter'), 'kitchen_dining/10_kitchen_island.png'),
    (('sink',), 'kitchen_dining/05_sink_base_cabinet.png'),
    (('book', 'shelf', 'shelves'), 'living_bedroom/08_low_bookcase.png'),
    (('dresser',), 'living_bedroom/13_wide_six_drawer_dresser.png'),
    (('chest',), 'living_bedroom/14_tall_five_drawer_chest.png'),
    (('wardrobe', 'closet', 'armoire'), 'living_bedroom/15_double_door_wardrobe.png'),
    (('nightstand', 'night stand', 'bedside'), 'living_bedroom/12_two_drawer_nightstand.png'),
    (('tv', 'television', 'media'), 'living_bedroom/07_television_cabinet.png'),
    (('shoe',), 'living_bedroom/20_shoe_storage_cabinet.png'),
    (('bench',), 'living_bedroom/18_bedroom_storage_bench.png'),
    (('vanity',), 'living_bedroom/16_dressing_vanity_with_stool.png'),
    (('console', 'entry', 'table'), 'living_bedroom/21_entry_console_table.png'),
    (('linen', 'towel'), 'bath_and_laundry/06_oak_linen_cupboard.png'),
    (('laundry', 'hamper'), 'essentials/08_lidded_wicker_hamper.png'),
    (('box', 'bin', 'crate', 'tote'), 'essentials/24_delivery_box.png'),
    (('basket',), 'essentials/05_open_laundry_basket.png'),
]
DEFAULT_SPRITE = 'kitchen_dining/06_drawer_base_cabinet.png'


def sprite_for(label):
    label = label.lower()
    return next((sprite for words, sprite in SPRITES if any(word in label for word in words)), DEFAULT_SPRITE)


def cells(sprite):
    """The grid cells a picture covers, as rooms.js draws it: 1/4 size, less its 8 pixel margin, in 32 pixel cells"""
    try:
        with open(os.path.join(DECOR, sprite), 'rb') as f:
            width, height = struct.unpack('>II', f.read(24)[16:24])
    except OSError:
        return 2, 2
    return tuple(max(1, math.ceil((size - 16) * 0.25 / 32)) for size in (width, height))


SCALE = 20 / 32  # old cells to new cells


def scaled(start, size, scale):
    """A rectangle's start and size along one side, with its edges scaled"""
    new_start = round(start * scale)
    return new_start, max(1, round((start + size) * scale) - new_start)


def scale_grid(connection, scale):
    rows = connection.execute(sa.text('SELECT id, x, y, width, height FROM buckets')).mappings().all()
    for row in rows:
        x, width = scaled(row['x'], row['width'], scale)
        y, height = scaled(row['y'], row['height'], scale)
        connection.execute(sa.text('UPDATE buckets SET x = :x, y = :y, width = :width, height = :height WHERE id = :id'),
                           {'x': x, 'y': y, 'width': width, 'height': height, 'id': row['id']})
    users = connection.execute(sa.text('SELECT id, rooms_columns, rooms_rows FROM users WHERE rooms_columns IS NOT NULL '
                                       'OR rooms_rows IS NOT NULL')).mappings().all()
    for user in users:
        size = {name: None if user[name] is None else min(200, max(5, math.ceil(user[name] * scale)))
                for name in ('rooms_columns', 'rooms_rows')}
        connection.execute(sa.text('UPDATE users SET rooms_columns = :rooms_columns, rooms_rows = :rooms_rows WHERE id = :id'),
                           {**size, 'id': user['id']})


def upgrade():
    with op.batch_alter_table('buckets', schema=None) as batch_op:
        batch_op.add_column(sa.Column('kind', sa.String(length=20), server_default='room', nullable=False))
        batch_op.add_column(sa.Column('sprite', sa.String(length=200), nullable=True))
        batch_op.add_column(sa.Column('storage', sa.Boolean(), server_default=sa.false(), nullable=False))
        batch_op.add_column(sa.Column('wall', sa.Integer(), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('floor', sa.Integer(), server_default='1', nullable=False))

    connection = op.get_bind()
    scale_grid(connection, SCALE)
    rows = connection.execute(sa.text('SELECT id, label, x, y, width, height, parent_id FROM buckets')).mappings().all()
    buckets = {row['id']: row for row in rows}
    for row in rows:
        parent = buckets.get(row['parent_id'])
        if parent is None:
            continue
        if parent['parent_id'] is None:
            # A space drawn in a room: furniture as big as its picture, kept inside the room where it can be
            sprite = sprite_for(row['label'])
            width, height = cells(sprite)
            x = max(parent['x'], min(row['x'], parent['x'] + parent['width'] - width))
            y = max(parent['y'], min(row['y'], parent['y'] + parent['height'] - height))
            connection.execute(sa.text(
                "UPDATE buckets SET kind = 'furniture', sprite = :sprite, storage = :storage, x = :x, y = :y, "
                "width = :width, height = :height WHERE id = :id"),
                {'sprite': sprite, 'storage': True, 'x': x, 'y': y, 'width': width, 'height': height, 'id': row['id']})
        else:
            connection.execute(sa.text(
                "UPDATE buckets SET kind = 'container', x = 0, y = 0, width = 1, height = 1 WHERE id = :id"),
                {'id': row['id']})


def downgrade():
    scale_grid(op.get_bind(), 1 / SCALE)
    with op.batch_alter_table('buckets', schema=None) as batch_op:
        batch_op.drop_column('floor')
        batch_op.drop_column('wall')
        batch_op.drop_column('storage')
        batch_op.drop_column('sprite')
        batch_op.drop_column('kind')
