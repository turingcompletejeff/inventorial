from flask import Flask
from flask_wtf import CSRFProtect
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_login import LoginManager
from sqlalchemy import text
from sqlalchemy.exc import OperationalError
from config import Config
from app.utils.filters import register_filters
import os
import time

__version__ = "0.3.0"

db = SQLAlchemy()
migrate = Migrate()
csrf = CSRFProtect()
login_manager = LoginManager()
login_manager.login_view = 'auth.login'
login_manager.login_message_category = 'warning'

def create_app(config_object=Config):
    app = Flask(__name__)
    app.config.from_object(config_object)

    # Configure log level
    log_level = app.config.get('LOGGING_LEVEL') or 'WARN'
    app.logger.setLevel(log_level)

    # enable CSRF globally
    csrf.init_app(app)
    # Initialize Flask extensions
    db.init_app(app)
    migrate.init_app(app, db)
    login_manager.init_app(app)

    wait_for_database(app)

    # register template filters
    register_filters(app)

    # Ensure upload folders exist
    os.makedirs(app.config['PROFILE_UPLOAD_FOLDER'], exist_ok=True)
    os.makedirs(app.config['LISTING_UPLOAD_FOLDER'], exist_ok=True)

    # Register blueprints
    from app.routes import (
        main_bp,
        auth_bp,
        admin_bp,
        health_bp,
        profile_bp,
        listing_bp,
        jira_bp,
        bucket_bp
    )

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(health_bp)
    app.register_blueprint(profile_bp)
    app.register_blueprint(listing_bp)
    app.register_blueprint(jira_bp)
    app.register_blueprint(bucket_bp)

    # Exempt health endpoint from CSRF (read-only, no auth required)
    csrf.exempt(health_bp)

    return app

def wait_for_database(app, max_retries=10, delay_seconds=3):
    """Block until the database accepts connections, re-raising the last error if it never does."""
    for attempt in range(1, max_retries + 1):
        try:
            with app.app_context():
                db.session.execute(text("SELECT 1"))
            app.logger.info("Database connection established.")
            return
        except OperationalError as e:
            app.logger.warning(f"Database not ready (attempt {attempt}/{max_retries}): {e}")
            if attempt == max_retries:
                raise
            time.sleep(delay_seconds)

@login_manager.user_loader
def load_user(user_id):
    from app.models import User
    return db.session.get(User, int(user_id))
