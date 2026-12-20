"""Pixel-art icons in static/img/inventory-UI. Buckets inside other buckets (containers) pick from
containers/, and items pick from items/, which has a folder for each group (items/food/...).
The files are read from disk, so new art can be dropped in without changing code."""
import os
from flask import current_app

ICON_FOLDER = os.path.join('img', 'inventory-UI')
CONTAINER_ICONS = 'containers'
ITEM_ICONS = 'items'
DEFAULT_CONTAINER_ICON = 'chest_closed.png'


def icon_choices(kind):
    """Sorted .png paths under static/img/inventory-UI/<kind>, relative to it: 'food/001_carrot.png'"""
    base = os.path.join(current_app.static_folder, ICON_FOLDER, kind)
    found = []
    for folder, _, files in os.walk(base):
        for name in files:
            if name.lower().endswith('.png'):
                found.append(os.path.relpath(os.path.join(folder, name), base).replace(os.sep, '/'))
    return sorted(found)


def icon_label(path):
    """'food/001_carrot.png' -> 'carrot'"""
    name = path.rsplit('/', 1)[-1].rsplit('.', 1)[0]
    parts = name.split('_')
    if parts[0].isdigit():
        parts = parts[1:]
    return ' '.join(parts) or name
