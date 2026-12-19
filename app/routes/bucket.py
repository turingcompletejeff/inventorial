from flask import Blueprint, render_template, request, jsonify, current_app
from flask_login import login_required
from sqlalchemy.exc import SQLAlchemyError
from app import db
from app.forms import BucketForm
from app.models import Bucket, Listing, GRID_COLUMNS, GRID_ROWS
from app.utils import require_role

# Rooms: rectangles on a grid that items are kept in. The column on listings is bucket_id.
bucket_bp = Blueprint('bucket', __name__)

def rooms_data():
    """Everything rooms.js draws: every bucket, and every item that isn't archived"""
    items = Listing.query.filter(Listing.status != 'archived').order_by(Listing.title).all()
    return {
        'buckets': [b.to_dict() for b in Bucket.query.order_by(Bucket.id)],
        'items': [{'id': i.id, 'title': i.title, 'status': i.status, 'quantity': i.quantity_on_hand,
                   'bucket_id': i.bucket_id} for i in items],
    }

@bucket_bp.route('/rooms')
@login_required
@require_role('inventory')
def rooms():
    """The rooms dashboard. ?bucket=<id> selects a bucket when the page opens"""
    return render_template('rooms.html',
                         data=rooms_data(),
                         selected=request.args.get('bucket', type=int),
                         columns=GRID_COLUMNS,
                         rows=GRID_ROWS,
                         current_page='rooms')

def save_bucket(bucket):
    """Validate the posted rectangle and write it to bucket. Returns a JSON response."""
    form = BucketForm()
    if not form.validate_on_submit():
        return jsonify({'success': False, 'error': form.first_error()}), 400

    parent = None
    if form.parent_id.data is not None:
        parent = db.session.get(Bucket, form.parent_id.data)
        if not parent:
            return jsonify({'success': False, 'error': 'The bucket it goes inside was not found'}), 400
        if not bucket.can_be_inside(parent):
            return jsonify({'success': False, 'error': 'A bucket cannot go inside itself'}), 400

    try:
        bucket.label = form.label.data
        bucket.color = form.color.data
        if bucket.id is None:
            bucket.x, bucket.y = form.x.data, form.y.data
        else:
            bucket.move_to(form.x.data, form.y.data)
        bucket.width, bucket.height = form.width.data, form.height.data
        bucket.parent = parent
        db.session.add(bucket)
        db.session.commit()
    except SQLAlchemyError as e:
        db.session.rollback()
        current_app.logger.error(f'Error saving bucket: {e}')
        return jsonify({'success': False, 'error': 'The bucket could not be saved. Please try again.'}), 500

    return jsonify({'success': True, 'bucket': bucket.to_dict(), **rooms_data()})

@bucket_bp.route('/buckets', methods=['POST'])
@login_required
@require_role('inventory')
def create_bucket():
    """Add a rectangle via AJAX"""
    return save_bucket(Bucket())

@bucket_bp.route('/buckets/<int:bucket_id>', methods=['POST'])
@login_required
@require_role('inventory')
def update_bucket(bucket_id):
    """Rename, recolor, move or resize a rectangle via AJAX. Moving it moves what's inside too"""
    bucket = db.session.get(Bucket, bucket_id)
    if not bucket:
        return jsonify({'success': False, 'error': 'Bucket not found'}), 404
    return save_bucket(bucket)

@bucket_bp.route('/buckets/<int:bucket_id>/delete', methods=['POST'])
@login_required
@require_role('inventory')
def delete_bucket(bucket_id):
    """Delete a rectangle via AJAX. What was inside it, buckets and items, moves up to its parent"""
    bucket = db.session.get(Bucket, bucket_id)
    if not bucket:
        return jsonify({'success': False, 'error': 'Bucket not found'}), 404

    for child in list(bucket.children):
        child.parent = bucket.parent
    for listing in list(bucket.listings):
        listing.bucket = bucket.parent
    db.session.delete(bucket)
    db.session.commit()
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
