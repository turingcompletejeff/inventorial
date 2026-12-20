"""Furniture and decorations for the rooms page, from static/img/inventory-UI/household_decor.

Each picture is a piece of furniture (a fridge, a dresser) or a decoration (a plant). Pieces that hold
things open an inventory window when clicked. walls_and_floors.png, in the same folder, is the tilesheet
for room walls and floors. The files are read from disk, so new pieces can be dropped into a subfolder.
"""
import math
import os
import struct
from flask import current_app
from app.utils.icons import ICON_FOLDER, icon_choices, icon_label

DECOR_ICONS = 'household_decor'
CELL_PX = 32  # screen pixels for each grid cell, and for each wall or floor tile
DECOR_SCALE = 0.25  # screen pixels for each pixel of furniture art
DECOR_PADDING = 8  # the furniture art has 8 empty pixels around each picture

# The tilesheet has 32 x 32 tiles, 1 pixel apart: 12 walls (4 tiles tall each), then 28 floors
WALL_COUNT = 12
FLOOR_COUNT = 28
DEFAULT_WALL = 0
DEFAULT_FLOOR = 1

# Pieces whose names have one of these words hold things by default
STORAGE_WORDS = ('cabinet', 'cupboard', 'dresser', 'chest', 'wardrobe', 'bookcase', 'refrigerator', 'pantry',
                 'nightstand', 'drawer', 'hamper', 'basket', 'box', 'bench', 'island', 'desk', 'console',
                 'linen', 'shoe', 'vanity', 'organizer', 'canister', 'bag', 'caddy', 'tower')


def decor_choices():
    """Every piece's path under household_decor: 'kitchen_dining/01_refrigerator_top_freezer.png'.
    The tilesheet, outside the subfolders, isn't a piece."""
    return [path for path in icon_choices(DECOR_ICONS) if '/' in path]


def png_size(path):
    """(width, height) of a PNG, from its header"""
    with open(path, 'rb') as f:
        header = f.read(24)
    return struct.unpack('>II', header[16:24])


def footprint(width, height):
    """The grid cells a picture covers, in (columns, rows), from its size in art pixels"""
    def cells(size):
        return max(1, math.ceil((size - 2 * DECOR_PADDING) * DECOR_SCALE / CELL_PX))
    return cells(width), cells(height)


def decor_size(sprite):
    """The cells a piece covers, from its picture"""
    return footprint(*png_size(os.path.join(current_app.static_folder, ICON_FOLDER, DECOR_ICONS, sprite)))


def holds_things(sprite):
    return any(word in sprite.lower() for word in STORAGE_WORDS)


def decor_catalog():
    """What the rooms page offers to place: each piece's path, name, group, size in cells and
    whether it holds things by default"""
    catalog = []
    for sprite in decor_choices():
        width, height = decor_size(sprite)
        catalog.append({'sprite': sprite, 'label': icon_label(sprite), 'group': sprite.split('/')[0].replace('_', ' '),
                        'width': width, 'height': height, 'storage': holds_things(sprite)})
    return catalog
