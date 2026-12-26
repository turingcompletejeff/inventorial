from flask import (Blueprint, render_template, redirect, url_for, flash, abort, request, jsonify,
                   current_app, send_from_directory)
from flask_login import login_required
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError
from decimal import Decimal
import os
import uuid
from app import db
from app.forms import ListingForm, ListingSourceForm
from app.forms.listing import MAX_QUANTITY
from app.models import Bucket, Listing, ListingImage, ListingSource, LISTING_STATUSES
from app.utils import require_role, validate_image_file, delete_uploaded_images, paginate_query
from app.utils.craigslist import CraigslistError, search_craigslist
from app.utils.ebay import EbayError, search_ebay
from app.utils.jira import JiraError, add_comment, document_to_text, get_issue

# Create a blueprint for listing routes
listing_bp = Blueprint('listing', __name__)

@listing_bp.route('/listings')
@login_required
@require_role('inventory')
def list_listings():
    """All listings, optionally filtered by status"""
    status = request.args.get('status', 'all')
    query = Listing.query.order_by(Listing.created_at.desc(), Listing.id.desc())
    if status in LISTING_STATUSES:
        query = query.filter_by(status=status)
    else:
        status = 'all'
        query = query.filter(Listing.status != 'archived')

    listings, total_pages, page, has_prev, has_next = paginate_query(
        query, request.args.get('page', 1, type=int), per_page=25)

    counts = {name: count for name, count in
              db.session.query(Listing.status, func.count(Listing.id)).group_by(Listing.status)}
    counts['all'] = sum(count for name, count in counts.items() if name != 'archived')

    return render_template('listings.html',
                         listings=listings,
                         statuses=['all'] + LISTING_STATUSES,
                         counts=counts,
                         status=status,
                         page=page,
                         total_pages=total_pages,
                         has_prev=has_prev,
                         has_next=has_next,
                         current_page='listings')

@listing_bp.route('/listings/new', methods=['GET', 'POST'])
@login_required
@require_role('inventory')
def new_listing():
    """Create a listing, optionally pre-filled from a JIRA ticket"""
    form = ListingForm()
    form.set_bucket_choices(Bucket.choices())
    form.set_icon_choices()
    if request.method == 'GET':
        # The rooms page links here with the selected bucket
        form.bucket_id.data = request.args.get('bucket_id', '')

    issue_key = request.args.get('issue_key')
    if request.method == 'GET' and issue_key:
        try:
            issue = get_issue(issue_key)
        except JiraError as e:
            flash(str(e), 'danger')
            return redirect(url_for('jira.tickets'))
        form.jira_issue_key.data = issue['key']
        form.title.data = issue['fields'].get('summary')
        form.description.data = document_to_text(issue['fields'].get('description'))

    if form.validate_on_submit():
        listing = Listing()
        if save_listing(form, listing):
            flash('Listing created!', 'success')
            return redirect(url_for('listing.view_listing', listing_id=listing.id))

    return render_template('edit_listing.html', form=form, listing=None, current_page='listings')

@listing_bp.route('/listings/<int:listing_id>')
@login_required
@require_role('inventory')
def view_listing(listing_id):
    listing = db.session.get(Listing, listing_id) or abort(404)
    return render_template('view_listing.html', listing=listing, form=ListingSourceForm(), current_page='listings')

@listing_bp.route('/listings/<int:listing_id>/edit', methods=['GET', 'POST'])
@login_required
@require_role('inventory')
def edit_listing(listing_id):
    listing = db.session.get(Listing, listing_id) or abort(404)
    form = ListingForm()
    form.set_bucket_choices(Bucket.choices())
    form.set_icon_choices()

    if request.method == 'GET':
        for name in LISTING_FIELDS + QUANTITY_FIELDS + ('jira_issue_key', 'status'):
            form[name].data = getattr(listing, name)
        form.bucket_id.data = str(listing.bucket_id or '')
        form.icon.data = listing.icon or ''
        for link in listing.listings:
            form.listings.append_entry(link)

    if form.validate_on_submit() and save_listing(form, listing):
        flash('Listing updated!', 'success')
        return redirect(url_for('listing.view_listing', listing_id=listing.id))

    return render_template('edit_listing.html', form=form, listing=listing, current_page='listings')

@listing_bp.route('/listings/<int:listing_id>/quantity', methods=['POST'])
@login_required
@require_role('inventory')
def change_quantity(listing_id):
    """Add one to the quantity on hand, or take one away, via AJAX. It stops at 0, but can go over
    max_quantity, which is the level to order up to and not a limit"""
    change = request.form.get('change', type=int)
    if change not in (1, -1):
        return jsonify({'success': False, 'error': 'The quantity can only go up or down by one'}), 400
    # Locked, so quick clicks are each counted
    listing = db.session.get(Listing, listing_id, with_for_update=True)
    if not listing:
        return jsonify({'success': False, 'error': 'Item not found'}), 404

    quantity = listing.quantity_on_hand
    error = None
    if change < 0 and quantity <= 0:
        error = f'There are no {listing.title} left to take away.'
    elif change > 0 and quantity >= MAX_QUANTITY:
        error = f'The quantity of {listing.title} cannot go any higher.'
    if error:
        db.session.rollback()
        return jsonify({'success': False, 'error': error, 'quantity': quantity}), 400

    listing.quantity_on_hand = quantity + change
    db.session.commit()
    return jsonify({'success': True, 'quantity': quantity + change})

@listing_bp.route('/listings/<int:listing_id>/delete', methods=['POST'])
@login_required
@require_role('inventory')
def delete_listing(listing_id):
    """Delete an item for good via AJAX, with its photos and comparables"""
    listing = db.session.get(Listing, listing_id)
    if not listing:
        return jsonify({'success': False, 'error': 'Item not found'}), 404

    filenames = [image.filename for image in listing.images]
    db.session.delete(listing)
    db.session.commit()
    delete_uploaded_images(current_app.config['LISTING_UPLOAD_FOLDER'], filenames)
    return jsonify({'success': True})

LISTING_FIELDS = ('title', 'condition', 'category', 'measurements', 'description',
                  'cost', 'min_quantity', 'max_quantity', 'list_price', 'sold_price')
QUANTITY_FIELDS = ('quantity_on_hand', 'quantity_on_order')

def save_listing(form, listing):
    """Write a validated form and its photos to a listing. Returns False, with a flash, if nothing was saved."""
    files = [f for f in form.images.data or [] if f and f.filename]
    for file in files:
        is_valid, error_msg = validate_image_file(file, current_app.config['LISTING_IMAGE_MAX_SIZE'])
        if not is_valid:
            flash(f'{file.filename}: {error_msg}', 'danger')
            return False

    folder = current_app.config['LISTING_UPLOAD_FOLDER']
    filenames = []
    try:
        for name in LISTING_FIELDS:
            setattr(listing, name, form[name].data)
        for name in QUANTITY_FIELDS:
            setattr(listing, name, form[name].data or 0)
        listing.set_listings(form.listings.data)
        listing.bucket_id = int(form.bucket_id.data) if form.bucket_id.data else None
        listing.icon = form.icon.data or None
        listing.jira_issue_key = form.jira_issue_key.data.upper() if form.jira_issue_key.data else None
        status_changed = listing.set_status(form.status.data)

        for file in files:
            filename = f"{uuid.uuid4().hex}.{file.filename.rsplit('.', 1)[1].lower()}"
            filenames.append(filename)
            file.save(os.path.join(folder, filename))
            listing.images.append(ListingImage(filename=filename))

        db.session.add(listing)
        db.session.commit()
    except (SQLAlchemyError, OSError) as e:
        db.session.rollback()
        delete_uploaded_images(folder, filenames)
        current_app.logger.error(f'Error saving listing: {e}')
        flash('The listing could not be saved. Please try again.', 'danger')
        return False

    if status_changed:
        comment_on_ticket(listing)
    return True

def comment_on_ticket(listing):
    """Tell the JIRA ticket that its item was listed or sold. Off unless JIRA_WRITE_BACK is set."""
    if not current_app.config['JIRA_WRITE_BACK'] or not listing.jira_issue_key:
        return
    if listing.status == 'listed':
        text, price = 'Listed for sale', listing.list_price
    elif listing.status == 'sold':
        text, price = 'Sold', listing.sold_price
    else:
        return

    try:
        add_comment(listing.jira_issue_key, f'{text} for ${price:,.2f}.' if price is not None else f'{text}.')
        flash(f'Added a comment to {listing.jira_issue_key}.', 'info')
    except JiraError as e:
        flash(f'Saved here, but {listing.jira_issue_key} was not updated. {e}', 'warning')

@listing_bp.route('/listings/<int:listing_id>/images/<int:image_id>/delete', methods=['POST'])
@login_required
@require_role('inventory')
def delete_image(listing_id, image_id):
    """Delete a photo via AJAX"""
    image = ListingImage.query.filter_by(id=image_id, listing_id=listing_id).first()
    if not image:
        return jsonify({'success': False, 'error': 'Photo not found'}), 404

    filename = image.filename
    db.session.delete(image)
    db.session.commit()
    delete_uploaded_images(current_app.config['LISTING_UPLOAD_FOLDER'], [filename])
    return jsonify({'success': True})

@listing_bp.route('/uploads/listings/<filename>')
@login_required
@require_role('inventory')
def listing_image(filename):
    """Serve listing photos"""
    return send_from_directory(current_app.config['LISTING_UPLOAD_FOLDER'], filename)

@listing_bp.route('/listings/<int:listing_id>/sources', methods=['POST'])
@login_required
@require_role('inventory')
def add_source(listing_id):
    """Add a comparable by hand. A link that is already there gets updated."""
    listing = db.session.get(Listing, listing_id) or abort(404)
    form = ListingSourceForm()

    if not form.validate_on_submit():
        return render_template('view_listing.html', listing=listing, form=form, current_page='listings')

    source = next((s for s in listing.sources if s.url == form.url.data), None)
    if not source:
        source = ListingSource(url=form.url.data)
        listing.sources.append(source)
    for name in ('title', 'price', 'location', 'condition'):
        setattr(source, name, form[name].data)
    listing.recalculate_prices()
    db.session.commit()

    flash('Comparable saved!', 'success')
    return redirect(url_for('listing.view_listing', listing_id=listing.id))

@listing_bp.route('/listings/<int:listing_id>/sources/<int:source_id>/delete', methods=['POST'])
@login_required
@require_role('inventory')
def delete_source(listing_id, source_id):
    """Delete a comparable via AJAX and recalculate pricing"""
    source = ListingSource.query.filter_by(id=source_id, listing_id=listing_id).first()
    if not source:
        return jsonify({'success': False, 'error': 'Comparable not found'}), 404

    listing = source.listing
    listing.sources.remove(source)
    listing.recalculate_prices()
    db.session.commit()
    return jsonify({'success': True})

@listing_bp.route('/listings/<int:listing_id>/sources/delete-all', methods=['POST'])
@login_required
@require_role('inventory')
def delete_all_sources(listing_id):
    """Delete every comparable via AJAX and clear pricing"""
    listing = db.session.get(Listing, listing_id)
    if not listing:
        return jsonify({'success': False, 'error': 'Listing not found'}), 404

    listing.sources.clear()
    listing.recalculate_prices()
    db.session.commit()
    return jsonify({'success': True})

@listing_bp.route('/listings/<int:listing_id>/research', methods=['POST'])
@login_required
@require_role('inventory')
def research(listing_id):
    """Search Craigslist or eBay for comparables via AJAX. Craigslist can take a minute or more."""
    listing = db.session.get(Listing, listing_id)
    if not listing:
        return jsonify({'success': False, 'error': 'Listing not found'}), 404
    site = request.form.get('site') or 'craigslist'
    if site not in ('craigslist', 'ebay'):
        return jsonify({'success': False, 'error': 'Unknown site to search'}), 400
    if listing.status == 'researching':
        return jsonify({'success': False, 'error': 'Research is already running for this listing'}), 409

    # An empty box means the title, which the box shows as its placeholder
    query = request.form.get('query', '').strip()[:200] or listing.title

    previous_status = listing.status
    listing.status = 'researching'
    db.session.commit()

    try:
        if site == 'ebay':
            results = search_ebay(query)
        else:
            results = search_craigslist(query, region=current_app.config['CRAIGSLIST_REGION'])
        added = save_results(listing, results)
        # Assigned directly, so going back to listed or sold keeps the original dates
        listing.status = 'ready' if previous_status == 'draft' else previous_status
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        listing.status = previous_status
        db.session.commit()
        if isinstance(e, (CraigslistError, EbayError)):
            return jsonify({'success': False, 'error': str(e)}), 502
        current_app.logger.exception('Research failed')
        return jsonify({'success': False, 'error': 'Research failed. Please try again.'}), 500

    return jsonify({'success': True, 'added': added})

def save_results(listing, results):
    """Add search results that aren't already on the listing. Returns how many were added."""
    known_urls = {s.url for s in listing.sources}
    added = 0
    for result in results:
        if result['url'] in known_urls:
            continue
        known_urls.add(result['url'])
        price = result['price']
        listing.sources.append(ListingSource(**{**result, 'price': None if price is None else Decimal(str(price))}))
        added += 1
    listing.recalculate_prices()
    return added
