from flask import Blueprint, render_template, redirect, url_for
from flask_login import current_user

# Create a blueprint for main routes
main_bp = Blueprint('main', __name__)

# Home page
@main_bp.route('/')
def index():
    # Listings are the home page for anyone who can see them
    if current_user.is_authenticated and (current_user.has_role('inventory') or current_user.is_admin()):
        return redirect(url_for('listing.list_listings'))
    return render_template('index.html', current_page="home")
