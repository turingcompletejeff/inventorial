from flask import Blueprint, render_template, redirect, url_for, flash, abort, request, jsonify, current_app
from flask_login import login_required, current_user
from functools import wraps
from app import db
from app.models import User, Role
from app.forms import EditUserForm, CreateUserForm, DeleteUserForm, DeleteRoleForm
from app.utils.pagination import paginate_query
from app.utils.image_utils import delete_uploaded_images
from sqlalchemy.exc import SQLAlchemyError
from datetime import datetime, timezone
from dateutil.relativedelta import relativedelta

# Create a blueprint for admin routes
admin_bp = Blueprint('admin', __name__)

def admin_required(f):
    """Decorator to require admin role for route access"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            flash('Please log in to access this page.', 'warning')
            return redirect(url_for('auth.login'))
        if not current_user.is_admin():
            flash('Admin access required.', 'danger')
            abort(403)
        return f(*args, **kwargs)
    return decorated_function

@admin_bp.route('/admin')
@login_required
@admin_required
def dashboard():
    """Admin dashboard with user management widget"""
    try:
        # Pagination
        page = request.args.get('page', 1, type=int)
        per_page = 10

        # Get users with pagination
        users_query = User.query.order_by(User.created_at.desc())
        users, total_pages, current_page, has_prev, has_next = paginate_query(users_query, page, per_page)

        # Get all roles for inline toggle
        all_roles = Role.query.order_by(Role.name).all()

        # Calculate statistics
        total_users = User.query.count()
        total_admins = User.query.filter(User.roles.any(Role.name == 'admin')).count()

        # Users created this month
        one_month_ago = datetime.now(timezone.utc) - relativedelta(months=1)
        users_this_month = User.query.filter(User.created_at >= one_month_ago).count()

        stats = {
            'total_users': total_users,
            'total_admins': total_admins,
            'users_this_month': users_this_month
        }

        return render_template('admin_dashboard.html',
                             users=users,
                             all_roles=all_roles,
                             stats=stats,
                             current_page=current_page,
                             total_pages=total_pages,
                             has_prev=has_prev,
                             has_next=has_next,
                             page='admin')

    except SQLAlchemyError as e:
        flash('Database error occurred while loading dashboard.', 'danger')
        current_app.logger.error(f"Dashboard error: {e}")
        return render_template('admin_dashboard.html',
                             users=[],
                             stats={'total_users': 0, 'total_admins': 0, 'users_this_month': 0},
                             current_page=1,
                             total_pages=1,
                             has_prev=False,
                             has_next=False,
                             page='admin')

@admin_bp.route('/admin/users/<int:user_id>/edit', methods=['GET', 'POST'])
@login_required
@admin_required
def edit_user(user_id):
    """Edit user information"""
    try:
        user = db.session.get(User, user_id) or abort(404)

        # Prevent editing self
        if user.id == current_user.id:
            flash('You cannot edit your own account from here. Use your profile page.', 'warning')
            return redirect(url_for('admin.dashboard'))

        # Get all available roles
        all_roles = Role.query.order_by(Role.name).all()
        form = EditUserForm()
        form.roles.choices = [(r.id, r.name) for r in all_roles]

        if form.validate_on_submit():
            # Check if username is unique (excluding current user)
            existing_user = User.query.filter(User.username == form.username.data, User.id != user_id).first()
            if existing_user:
                flash('Username already exists.', 'danger')
                return render_template('admin_edit_user.html', form=form, user=user)

            # Check if email is unique (excluding current user)
            existing_email = User.query.filter(User.email == form.email.data, User.id != user_id).first()
            if existing_email:
                flash('Email already exists.', 'danger')
                return render_template('admin_edit_user.html', form=form, user=user)

            user.username = form.username.data
            user.email = form.email.data

            # Update roles
            selected_role_ids = form.roles.data

            # Security check: Prevent removing last admin
            admin_role = Role.query.filter_by(name='admin').first()
            if user.has_role('admin') and admin_role and admin_role.id not in selected_role_ids:
                admin_count = User.query.join(User.roles).filter(Role.name == 'admin').count()
                if admin_count <= 1:
                    flash('Cannot remove admin role from the last admin user.', 'danger')
                    return render_template('admin_edit_user.html', form=form, user=user)

            # Clear and reassign roles
            user.roles = []
            for role_id in selected_role_ids:
                role = db.session.get(Role, role_id)
                if role:
                    user.roles.append(role)

            db.session.commit()

            flash(f'User {user.username} updated successfully!', 'success')
            return redirect(url_for('admin.dashboard'))

        # Pre-populate form
        if request.method == 'GET':
            form.username.data = user.username
            form.email.data = user.email
            form.roles.data = [r.id for r in user.roles]

        return render_template('admin_edit_user.html', form=form, user=user)

    except SQLAlchemyError as e:
        db.session.rollback()
        flash('Database error occurred while editing user.', 'danger')
        current_app.logger.error(f"Edit user error: {e}")
        return redirect(url_for('admin.dashboard'))

@admin_bp.route('/admin/users/create', methods=['GET', 'POST'])
@login_required
@admin_required
def create_user():
    """Create new user"""
    form = CreateUserForm()

    if form.validate_on_submit():
        try:
            # Check if username exists
            existing_user = User.query.filter_by(username=form.username.data).first()
            if existing_user:
                flash('Username already exists.', 'danger')
                return render_template('admin_create_user.html', form=form)

            # Check if email exists
            existing_email = User.query.filter_by(email=form.email.data).first()
            if existing_email:
                flash('Email already exists.', 'danger')
                return render_template('admin_create_user.html', form=form)

            # Create new user
            user = User(username=form.username.data, email=form.email.data)
            user.set_password(form.password.data)
            db.session.add(user)
            db.session.commit()

            flash(f'User {user.username} created successfully!', 'success')
            return redirect(url_for('admin.dashboard'))

        except SQLAlchemyError as e:
            db.session.rollback()
            flash('Database error occurred while creating user.', 'danger')
            current_app.logger.error(f"Create user error: {e}")

    return render_template('admin_create_user.html', form=form)

@admin_bp.route('/admin/users/<int:user_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_user(user_id):
    """Delete user"""
    try:
        user = db.session.get(User, user_id) or abort(404)

        # Prevent deleting self
        if user.id == current_user.id:
            flash('You cannot delete your own account.', 'danger')
            return redirect(url_for('admin.dashboard'))

        form = DeleteUserForm()
        if form.validate_on_submit():
            username = user.username

            # Store profile image filenames before database deletion
            # Pattern: {user_id}_thumb.png and {user_id}_profile.png
            profile_images = []
            if user.profile_picture:
                # User.profile_picture stores the thumbnail filename
                profile_images.append(user.profile_picture)

                # Also delete the corresponding original profile picture
                # Pattern: X_thumb.png -> X_profile.png
                thumb_filename = user.profile_picture
                if '_thumb.' in thumb_filename:
                    original_filename = thumb_filename.replace('_thumb.', '_profile.')
                    profile_images.append(original_filename)

            # Delete database record first
            db.session.delete(user)
            db.session.commit()

            # Clean up associated profile image files
            if profile_images:
                result = delete_uploaded_images(
                    current_app.config['PROFILE_UPLOAD_FOLDER'],
                    profile_images
                )

                # Enhanced flash message based on cleanup results
                if result['errors']:
                    flash(f"User {username} deleted, but {len(result['errors'])} image(s) could not be removed.", 'warning')
                    current_app.logger.warning(f"User {user_id} deleted with image cleanup errors: {result['errors']}")
                else:
                    flash(f'User {username} and associated images deleted successfully.', 'success')
            else:
                flash(f'User {username} deleted successfully.', 'success')
        else:
            flash('Invalid request.', 'danger')

        return redirect(url_for('admin.dashboard'))

    except SQLAlchemyError as e:
        db.session.rollback()
        flash('Database error occurred while deleting user.', 'danger')
        current_app.logger.error(f"Delete user error: {e}")
        return redirect(url_for('admin.dashboard'))

@admin_bp.route('/admin/users/<int:user_id>/toggle-role/<role_name>', methods=['POST'])
@login_required
@admin_required
def toggle_user_role(user_id, role_name):
    """Toggle a role for a user via AJAX"""
    try:
        user = db.session.get(User, user_id) or abort(404)
        role = Role.query.filter_by(name=role_name).first_or_404()

        has_role = user.has_role(role_name)

        # Security: Prevent removing last admin
        if has_role and role_name == 'admin':
            admin_count = User.query.join(User.roles).filter(Role.name == 'admin').count()
            if admin_count <= 1:
                return jsonify({
                    'success': False,
                    'error': 'Cannot remove the last admin user'
                }), 400

        # Security: Prevent self-demotion
        if user.id == current_user.id and has_role and role_name == 'admin':
            return jsonify({
                'success': False,
                'error': 'Cannot remove your own admin role'
            }), 400

        # Toggle role
        if has_role:
            user.roles.remove(role)
        else:
            user.roles.append(role)

        db.session.commit()

        return jsonify({
            'success': True,
            'has_role': not has_role,
            'role': role_name
        })

    except SQLAlchemyError as e:
        db.session.rollback()
        return jsonify({
            'success': False,
            'error': 'Database error occurred'
        }), 500

@admin_bp.route('/admin/roles')
@login_required
@admin_required
def roles():
    """
    Role management page - view and edit all roles and their badge colors.

    Displays a table of all roles with their properties:
    - Name
    - Description
    - Badge color (with live preview)
    - Edit capabilities

    Returns:
        Rendered admin_roles.html template with all roles

    Requires:
        - User must be authenticated (@login_required)
        - User must have admin role (@admin_required)
    """
    try:
        # Get all roles ordered by name
        all_roles = Role.query.order_by(Role.name).all()

        return render_template('admin_roles.html',
                             roles=all_roles,
                             page='admin')

    except SQLAlchemyError as e:
        flash('Database error occurred while loading roles.', 'danger')
        current_app.logger.error(f"Roles management error: {e}")
        return redirect(url_for('admin.dashboard'))

@admin_bp.route('/admin/roles/<int:role_id>/update', methods=['POST'])
@login_required
@admin_required
def update_role(role_id):
    """
    Update a role's properties (name, description, badge_color) via AJAX.

    Args:
        role_id: Role ID from URL parameter

    Expects JSON payload:
        {
            'name': str,
            'description': str (optional),
            'badge_color': str (hex color code)
        }

    Returns:
        JSON response:
            Success: {'status': 'success', 'role': {name, description, badge_color}}
            Error: {'status': 'error', 'message': str}

    Validation:
        - Name: 2-50 characters, unique across roles
        - Badge color: Valid hex format (#RGB or #RRGGBB)
        - Description: Optional, max 200 characters
    """
    try:
        # Get JSON data
        data = request.get_json()

        if not data:
            return jsonify({
                'status': 'error',
                'message': 'No data provided'
            }), 400

        name = data.get('name', '').strip()
        description = data.get('description', '').strip()
        badge_color = data.get('badge_color')

        # Validate required fields
        if not name or not badge_color:
            return jsonify({
                'status': 'error',
                'message': 'Missing required fields'
            }), 400

        # Get the role
        role = db.session.get(Role, role_id)
        if not role:
            return jsonify({
                'status': 'error',
                'message': 'Role not found'
            }), 404

        # Validate name length
        if len(name) < 2 or len(name) > 50:
            return jsonify({
                'status': 'error',
                'message': 'Role name must be between 2 and 50 characters'
            }), 400

        # Check if new name conflicts with existing role (excluding current)
        existing_role = Role.query.filter(
            Role.name == name,
            Role.id != role_id
        ).first()
        if existing_role:
            return jsonify({
                'status': 'error',
                'message': f'Role name "{name}" already exists'
            }), 400

        # Validate description length
        if description and len(description) > 200:
            return jsonify({
                'status': 'error',
                'message': 'Description must not exceed 200 characters'
            }), 400

        # Validate hex color format
        if not Role.validate_hex_color(badge_color):
            return jsonify({
                'status': 'error',
                'message': 'Invalid hex color format. Use #RGB or #RRGGBB format.'
            }), 400

        # Capture old values for audit logging
        old_name = role.name

        # Update role
        role.name = name
        role.description = description if description else None
        role.badge_color = badge_color
        db.session.commit()

        # Audit logging
        current_app.logger.info(
            f"Role '{old_name}' updated by user {current_user.id} ({current_user.username}): "
            f"name='{name}', desc='{description}', color={badge_color}"
        )

        return jsonify({
            'status': 'success',
            'role': {
                'name': role.name,
                'description': role.description,
                'badge_color': role.badge_color
            }
        }), 200

    except SQLAlchemyError as e:
        db.session.rollback()
        current_app.logger.error(f"Error updating role: {e}")
        return jsonify({
            'status': 'error',
            'message': 'Database error occurred'
        }), 500
    except Exception as e:
        current_app.logger.error(f"Unexpected error updating role: {e}")
        return jsonify({
            'status': 'error',
            'message': 'An unexpected error occurred'
        }), 500


@admin_bp.route('/admin/roles/create', methods=['POST'])
@login_required
@admin_required
def create_role():
    """
    Create a new role via AJAX.

    Expects JSON payload:
        {
            'name': str,
            'description': str (optional),
            'badge_color': str (hex color code)
        }

    Returns:
        JSON response:
            Success: {'status': 'success', 'role': {id, name, description, badge_color}}
            Error: {'status': 'error', 'message': str}
    """
    try:
        data = request.get_json()

        if not data:
            return jsonify({
                'status': 'error',
                'message': 'No data provided'
            }), 400

        name = data.get('name', '').strip()
        description = data.get('description', '').strip()
        badge_color = data.get('badge_color', '#58cc02')

        # Validate name
        if not name or len(name) < 2:
            return jsonify({
                'status': 'error',
                'message': 'Role name must be at least 2 characters'
            }), 400

        if len(name) > 50:
            return jsonify({
                'status': 'error',
                'message': 'Role name must not exceed 50 characters'
            }), 400

        # Check for duplicate name
        existing_role = Role.query.filter_by(name=name).first()
        if existing_role:
            return jsonify({
                'status': 'error',
                'message': f'Role "{name}" already exists'
            }), 400

        # Validate description
        if description and len(description) > 200:
            return jsonify({
                'status': 'error',
                'message': 'Description must not exceed 200 characters'
            }), 400

        # Validate color
        if not Role.validate_hex_color(badge_color):
            return jsonify({
                'status': 'error',
                'message': 'Invalid hex color format'
            }), 400

        # Create role
        role = Role(
            name=name,
            description=description if description else None,
            badge_color=badge_color
        )
        db.session.add(role)
        db.session.commit()

        # Audit logging
        current_app.logger.info(
            f"Role '{role.name}' created via AJAX by user {current_user.id} ({current_user.username})"
        )

        return jsonify({
            'status': 'success',
            'role': {
                'id': role.id,
                'name': role.name,
                'description': role.description,
                'badge_color': role.badge_color
            }
        }), 201

    except SQLAlchemyError as e:
        db.session.rollback()
        current_app.logger.error(f"Error creating role via AJAX: {e}")
        return jsonify({
            'status': 'error',
            'message': 'Database error occurred'
        }), 500
    except Exception as e:
        current_app.logger.error(f"Unexpected error creating role: {e}")
        return jsonify({
            'status': 'error',
            'message': 'An unexpected error occurred'
        }), 500


@admin_bp.route('/admin/roles/<int:role_id>/delete', methods=['POST'])
@login_required
@admin_required
def delete_role(role_id):
    """Delete role"""
    try:
        role = db.session.get(Role, role_id) or abort(404)
        form = DeleteRoleForm()

        if form.validate_on_submit():
            # Check if role is assigned to any users
            if role.assigned_users:
                flash(f'Cannot delete role "{role.name}" - it is assigned to {len(role.assigned_users)} user(s).', 'danger')
                return redirect(url_for('admin.roles'))

            role_name = role.name
            db.session.delete(role)
            db.session.commit()

            current_app.logger.info(f"Role '{role_name}' deleted by user {current_user.id} ({current_user.username})")
            flash(f'Role "{role_name}" deleted successfully!', 'success')
        else:
            flash('Invalid request.', 'danger')

        return redirect(url_for('admin.roles'))

    except SQLAlchemyError as e:
        db.session.rollback()
        flash('Database error occurred while deleting role.', 'danger')
        current_app.logger.error(f"Delete role error: {e}")
        return redirect(url_for('admin.roles'))
