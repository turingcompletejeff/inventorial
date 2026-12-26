import math
from flask import Blueprint, render_template, request, jsonify, current_app, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import SQLAlchemyError
from app import db
from app.forms import BucketForm
from app.models import (Bucket, Listing, DEFAULT_GRID_COLUMNS, DEFAULT_GRID_ROWS, MAX_GRID_COLUMNS,
                        MAX_GRID_ROWS)
from app.utils import (require_role, icon_choices, icon_label, CONTAINER_ICONS, DEFAULT_CONTAINER_ICON, decor_catalog,
                       decor_size, WALL_COUNT, FLOOR_COUNT)
from app.utils.decor import CELL_PX, DECOR_SCALE

# Rooms: rooms on a grid, with furniture in them, that items are kept in. The column on listings is bucket_id.
bucket_bp = Blueprint('bucket', __name__)

MAX_BUCKETS = 500
BUCKET_FIELDS = ('label', 'kind', 'color', 'style', 'icon', 'sprite', 'storage', 'flipped', 'wall', 'floor', 'x', 'y',
                 'width', 'height', 'parent_id')
TEXT_FIELDS = ('label', 'kind', 'color', 'style', 'icon', 'sprite')
# What each kind of bucket can be inside: rooms are inside nothing, furniture stands in a room, and a
# container is inside furniture that holds things, or inside another container
PARENT_KINDS = {'room': (None,), 'furniture': ('room',), 'container': ('furniture', 'container')}
PLACES = {'room': 'a room cannot be inside anything.', 'furniture': 'furniture must stand in a room.',
          'container': 'a container must be inside furniture or another container.'}

def rooms_data():
    """Everything rooms.js draws: every bucket, every item that isn't archived, and the ids of the items to restock"""
    items = Listing.query.filter(Listing.status != 'archived').order_by(Listing.title).all()
    return {
        'buckets': [b.to_dict() for b in Bucket.query.order_by(Bucket.id)],
        'items': [item_data(i) for i in items],
        'restock': [id for id, in Listing.below_min().order_by(Listing.id).with_entities(Listing.id)],
    }

def money(value):
    return None if value is None else f'{value:.2f}'

def item_data(item):
    """What rooms.js shows for an item: its slot, and the small window that opens when it's clicked"""
    return {'id': item.id, 'title': item.title, 'status': item.status, 'quantity': item.quantity_on_hand,
            'min': item.min_quantity, 'max': item.max_quantity, 'bucket_id': item.bucket_id, 'icon': item.icon, 'condition': item.condition,
            'cost': money(item.cost), 'price': money(item.list_price or item.suggested_price),
            'photo': url_for('listing.listing_image', filename=item.images[0].filename) if item.images else None}

def grid_size(buckets):
    """The current user's grid in cells: what they saved, or the default, grown to fit every bucket"""
    columns = math.ceil(max([current_user.rooms_columns or DEFAULT_GRID_COLUMNS] + [b['x'] + b['width'] for b in buckets]))
    rows = math.ceil(max([current_user.rooms_rows or DEFAULT_GRID_ROWS] + [b['y'] + b['height'] for b in buckets]))
    return min(columns, MAX_GRID_COLUMNS), min(rows, MAX_GRID_ROWS)

def layout_error(message):
    return jsonify({'success': False, 'error': message}), 400

@bucket_bp.route('/rooms')
@login_required
@require_role('inventory')
def rooms():
    """The rooms dashboard. ?bucket=<id> selects a bucket when the page opens.
    It opens to view the rooms, or to edit them with ?edit=1 or when there are none yet"""
    data = rooms_data()
    columns, rows = grid_size(data['buckets'])
    return render_template('rooms.html',
                         data=data,
                         editing=bool(request.args.get('edit')) or not data['buckets'],
                         selected=request.args.get('bucket', type=int),
                         columns=columns,
                         rows=rows,
                         max_columns=MAX_GRID_COLUMNS,
                         max_rows=MAX_GRID_ROWS,
                         container_icons=[(icon, icon_label(icon)) for icon in icon_choices(CONTAINER_ICONS)],
                         default_container_icon=DEFAULT_CONTAINER_ICON,
                         decor=decor_catalog(),
                         cell_px=CELL_PX,
                         decor_scale=DECOR_SCALE,
                         wall_count=WALL_COUNT,
                         floor_count=FLOOR_COUNT,
                         current_page='home')

@bucket_bp.route('/rooms/layout', methods=['POST'])
@login_required
@require_role('inventory')
def save_layout():
    """Save every bucket at once, from the edit mode of rooms.js, via AJAX.

    The JSON body is {'columns': ..., 'rows': ..., 'buckets': [...]}: the user's grid size, which is saved
    for them, and every bucket, each with an id and BUCKET_FIELDS. New buckets have negative ids,
    which parent_id can point to. Buckets left out are deleted, and their items move up to the nearest
    bucket that is kept, or out of every room. Furniture is as big as its picture, and containers have
    no place on the grid. Items in furniture that no longer holds things move to its room.
    """
    body = request.get_json(silent=True)
    body = body if isinstance(body, dict) else {}
    entries, columns, rows = body.get('buckets'), body.get('columns'), body.get('rows')
    if not isinstance(entries, list) or len(entries) > MAX_BUCKETS:
        return layout_error('The layout could not be read. Please reload the page.')
    if type(columns) is not int or type(rows) is not int or not (1 <= columns <= MAX_GRID_COLUMNS) \
            or not (1 <= rows <= MAX_GRID_ROWS):
        return layout_error(f'The grid can be from 1 x 1 up to {MAX_GRID_COLUMNS} x {MAX_GRID_ROWS}.')

    forms = {}
    for entry in entries:
        if not isinstance(entry, dict) or type(entry.get('id')) is not int:
            return layout_error('The layout could not be read. Please reload the page.')
        values = {name: entry.get(name) for name in BUCKET_FIELDS}
        for name in TEXT_FIELDS:
            values[name] = None if values[name] is None else str(values[name])
        for name in ('storage', 'flipped'):
            values[name] = values[name] is True
        form = BucketForm(formdata=None, data=values, meta={'csrf': False})
        if not form.validate():
            return layout_error(f"{values['label'] or 'A bucket'}: {form.first_error()}")
        if entry['id'] in forms:
            return layout_error('The layout could not be read. Please reload the page.')
        if form.kind.data == 'furniture':
            form.width.data, form.height.data = decor_size(form.sprite.data)
        else:
            form.sprite.data, form.storage.data, form.flipped.data = None, False, False
        if form.kind.data == 'container':
            form.x.data, form.y.data, form.width.data, form.height.data = 0, 0, 1, 1
        if form.x.data + form.width.data > columns or form.y.data + form.height.data > rows:
            return layout_error(f'{form.label.data} does not fit on the grid. Make the grid bigger.')
        forms[entry['id']] = form

    existing = {b.id: b for b in Bucket.query.all()}
    if any(id > 0 and id not in existing for id in forms):
        return layout_error('A bucket was deleted somewhere else. Please reload the page.')

    parents = {id: form.parent_id.data for id, form in forms.items()}
    for id in parents:
        seen, parent = {id}, parents[id]
        while parent is not None:
            if parent not in parents:
                return layout_error(f'{forms[id].label.data} is inside a bucket that is not there.')
            if parent in seen:
                return layout_error('A bucket cannot go inside itself.')
            seen.add(parent)
            parent = parents[parent]
    for id, form in forms.items():
        parent, kind = forms.get(parents[id]), form.kind.data
        parent_kind = parent.kind.data if parent else None
        if parent_kind not in PARENT_KINDS[kind]:
            return layout_error(f'{form.label.data}: {PLACES[kind]}')
        if kind == 'container' and parent_kind == 'furniture' and not parent.storage.data:
            return layout_error(f'{form.label.data}: {parent.label.data} is only for looks and does not hold things.')

    try:
        deleted = [b for id, b in existing.items() if id not in forms]
        for bucket in deleted:
            keeper = next((a for a in bucket.ancestors() if a.id in forms), None)
            for listing in list(bucket.listings):
                listing.bucket = keeper

        kept = {}
        for id, form in forms.items():
            bucket = existing.get(id) or Bucket()
            for name in BUCKET_FIELDS[:-1]:
                setattr(bucket, name, (form[name].data or None) if name in ('icon', 'sprite') else form[name].data)
            db.session.add(bucket)
            kept[id] = bucket
        for id, bucket in kept.items():
            bucket.parent = kept.get(parents[id])
            if bucket.kind == 'furniture' and not bucket.storage:
                for listing in list(bucket.listings):
                    listing.bucket = bucket.parent

        for bucket in deleted:
            db.session.delete(bucket)
        current_user.rooms_columns, current_user.rooms_rows = columns, rows
        db.session.commit()
    except SQLAlchemyError as e:
        db.session.rollback()
        current_app.logger.error(f'Error saving the rooms layout: {e}')
        return jsonify({'success': False, 'error': 'The rooms could not be saved. Please try again.'}), 500

    return jsonify({'success': True, 'columns': columns, 'rows': rows, **rooms_data()})

@bucket_bp.route('/listings/<int:listing_id>/bucket', methods=['POST'])
@login_required
@require_role('inventory')
def move_listing(listing_id):
    """Put an item in a bucket via AJAX. An empty bucket_id takes it out of every bucket"""
    listing = db.session.get(Listing, listing_id)
    if not listing:
        return jsonify({'success': False, 'error': 'Item not found'}), 404

    bucket_id = request.form.get('bucket_id', '').strip()
    bucket = None
    if bucket_id:
        bucket = db.session.get(Bucket, int(bucket_id)) if bucket_id.isdigit() else None
        if not bucket:
            return jsonify({'success': False, 'error': 'Bucket not found'}), 404
        if not bucket.holds_things:
            return jsonify({'success': False, 'error': f'{bucket.label} is only for looks. Pick something that holds things.'}), 400

    listing.bucket = bucket
    db.session.commit()
    return jsonify({'success': True, **rooms_data()})
