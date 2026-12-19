"""Route blueprints for inventorial application."""
from .main import main_bp
from .auth import auth_bp
from .admin import admin_bp
from .health import health_bp
from .profile import profile_bp
from .listing import listing_bp
from .jira import jira_bp
from .bucket import bucket_bp

__all__ = [
    'main_bp',
    'auth_bp',
    'admin_bp',
    'health_bp',
    'profile_bp',
    'listing_bp',
    'jira_bp',
    'bucket_bp',
]
