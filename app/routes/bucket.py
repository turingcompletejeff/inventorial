from flask import Blueprint, render_template, request, jsonify, current_app
from flask_login import login_required
from sqlalchemy.exc import SQLAlchemyError
from app import db
from app.forms import BucketForm
from app.models import Bucket, Listing, GRID_COLUMNS, GRID_ROWS
from app.utils import require_role

# Rooms: rectangles on a grid that items are kept in. The column on listings is bucket_id.
bucket_bp = Blueprint('bucket', __name__)

MAX_BUCKETS = 500
BUCKET_FIELDS = ('label', 'color', 'x', 'y', 'width', 'height', 'parent_id')

def rooms_data():
    """Everything rooms.js draws: every bucket, and every item that isn't archived"""
    items = Listing.query.filter(Listing.status != 'archived').order_by(Listing.title).all()
    return {
        'buckets': [b.to_dict() for b in Bucket.query.order_by(Bucket.id)],
        'items': [{'id': i.id, 'title': i.title, 'status': i.status, 'quantity': i.quantity_on_hand,
                   'bucket_id': i.bucket_id} for i in items],
    }

def layout_error(message):
    return jsonify({'success': False, 'error': message}), 400

@bucket_bp.route('/rooms')
@login_required
@require_role('inventory')
def rooms():
    """The rooms dashboard. ?bucket=<id> selects a bucket when the page opens.
    It opens to view the rooms, or to edit them with ?edit=1 or when there are none yet"""
    data = rooms_data()
    return render_template('rooms.html',
                         data=data,
                         editing=bool(request.args.get('edit')) or not data['buckets'],
                         selected=request.args.get('bucket', type=int),
                         columns=GRID_COLUMNS,
                         rows=GRID_ROWS,
                         current_page='rooms')

@bucket_bp.route('/rooms/layout', methods=['POST'])
@login_required
@require_role('inventory')
def save_layout():
    """Save every bucket at once, from the edit mode of rooms.js, via AJAX.

    The JSON body is {'buckets': [...]}, each with an id and BUCKET_FIELDS. New buckets have negative ids,
    which parent_id can point to. Buckets left out are deleted, and their items move up to the nearest
    bucket that is kept, or out of every room.
    """
    entries = (request.get_json(silent=True) or {}).get('buckets')
    if not isinstance(entries, list) or len(entries) > MAX_BUCKETS:
        return layout_error('The layout could not be read. Please reload the page.')

    forms = {}
    for entry in entries:
        if not isinstance(entry, dict) or type(entry.get('id')) is not int:
            return layout_error('The layout could not be read. Please reload the page.')
        values = {name: entry.get(name) for name in BUCKET_FIELDS}
        for name in ('label', 'color'):
            values[name] = None if values[name] is None else str(values[name])
        form = BucketForm(formdata=None, data=values, meta={'csrf': False})
        if not form.validate():
            return layout_error(f"{values['label'] or 'A bucket'}: {form.first_error()}")
        if entry['id'] in forms:
            return layout_error('The layout could not be read. Please reload the page.')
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

    try:
        deleted = [b for id, b in existing.items() if id not in forms]
        for bucket in deleted:
            keeper = next((a for a in bucket.ancestors() if a.id in forms), None)
            for listing in list(bucket.listings):
                listing.bucket = keeper

        kept = {}
        for id, form in forms.items():
            bucket = existing.get(id) or Bucket()
            for name in ('label', 'color', 'x', 'y', 'width', 'height'):
                setattr(bucket, name, form[name].data)
            db.session.add(bucket)
            kept[id] = bucket
        for id, bucket in kept.items():
            bucket.parent = kept.get(parents[id])

        for bucket in deleted:
            db.session.delete(bucket)
        db.session.commit()
    except SQLAlchemyError as e:
        db.session.rollback()
        current_app.logger.error(f'Error saving the rooms layout: {e}')
        return jsonify({'success': False, 'error': 'The rooms could not be saved. Please try again.'}), 500

    return jsonify({'success': True, **rooms_data()})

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

    listing.bucket = bucket
    db.session.commit()
    return jsonify({'success': True, **rooms_data()})
