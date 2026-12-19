"""
Pytest configuration and fixtures for inventorial application tests.

Provides fixtures for:
- Flask app instances (with in-memory SQLite)
- Test clients (unauthenticated and authenticated)
- User and role fixtures (regular, inventory, admin)
- CSRF token handling
- Mock file uploads
"""

import io
import os
import shutil
import tempfile

import pytest

# Set TESTING environment variable BEFORE any app imports
# This ensures Config class uses SQLite instead of PostgreSQL
os.environ['TESTING'] = 'true'

from app import create_app, db as _db
from app.models import User, Role
from config import Config


class TestConfig(Config):
    """Config overrides for tests: in-memory SQLite, CSRF off, throwaway upload folder."""
    __test__ = False  # not a test class, despite the name
    TESTING = True
    WTF_CSRF_ENABLED = False  # Disable CSRF for most tests
    SECRET_KEY = 'test-secret-key'
    REGISTRATION_ENABLED = True
    TIMEZONE = 'UTC'  # tests assert on UTC output unless they set a zone
    PROFILE_UPLOAD_FOLDER = os.path.join(tempfile.gettempdir(), 'inventorial-test-profiles')
    LISTING_UPLOAD_FOLDER = os.path.join(tempfile.gettempdir(), 'inventorial-test-listings')
    # Fake JIRA details, so tests never use the ones in .env
    JIRA_SITE_URL = 'https://jira.test'
    JIRA_EMAIL = 'jira@example.com'
    JIRA_API_TOKEN = 'fake-token'
    JIRA_CLOUD_ID = None
    JIRA_PROJECT = 'listing-assistant'
    JIRA_TODO_STATUS = 'TO DO'
    JIRA_LABEL = 'LISTING'
    JIRA_TIMEOUT = 10
    JIRA_WRITE_BACK = False
    # Fake eBay keys, so tests never use the ones in .env
    EBAY_CLIENT_ID = 'fake-ebay-id'
    EBAY_CLIENT_SECRET = 'fake-ebay-secret'
    EBAY_ENV = 'production'
    EBAY_MARKETPLACE = 'EBAY_US'
    EBAY_TIMEOUT = 10
    SERVER_NAME = 'localhost.localdomain'  # Required for url_for outside request context


@pytest.fixture(scope='function')
def app():
    """Create the application through the real factory, with test config."""
    test_app = create_app(TestConfig)

    with test_app.app_context():
        yield test_app
        _db.session.remove()
        _db.engine.dispose()

    shutil.rmtree(TestConfig.PROFILE_UPLOAD_FOLDER, ignore_errors=True)
    shutil.rmtree(TestConfig.LISTING_UPLOAD_FOLDER, ignore_errors=True)


@pytest.fixture(scope='function')
def db(app):
    """Create every table before a test and drop them after it."""
    _db.create_all()
    yield _db
    _db.session.remove()
    _db.drop_all()


@pytest.fixture(scope='function')
def client(app, db):
    """
    Provide a test client for making requests to the application.

    This is an unauthenticated client suitable for testing public routes.
    """
    return app.test_client()


@pytest.fixture(scope='function')
def runner(app):
    """
    Provide a test CLI runner for testing Flask CLI commands.
    """
    return app.test_cli_runner()


# ============================================================================
# Role Fixtures
# ============================================================================

@pytest.fixture(scope='function')
def admin_role(db):
    """Create and return an admin role."""
    role = Role(name='admin', description='Administrator role with full access')
    db.session.add(role)
    db.session.commit()
    return role


@pytest.fixture(scope='function')
def inventory_role(db):
    """Create and return a inventory role."""
    role = Role(name='inventory', description='Can manage inventory items and listings')
    db.session.add(role)
    db.session.commit()
    return role


# ============================================================================
# User Fixtures
# ============================================================================

@pytest.fixture(scope='function')
def regular_user(db):
    """
    Create and return a regular user without any special roles.

    Credentials:
        username: testuser
        password: password123
        email: test@example.com
    """
    user = User(username='testuser', email='test@example.com')
    user.set_password('password123')
    db.session.add(user)
    db.session.commit()
    return user


@pytest.fixture(scope='function')
def inventory_user(db, inventory_role):
    """
    Create and return a user with inventory role.

    Credentials:
        username: inventory
        password: invpass123
        email: inventory@example.com
    """
    user = User(username='inventory', email='inventory@example.com')
    user.set_password('invpass123')
    user.roles.append(inventory_role)
    db.session.add(user)
    db.session.commit()
    return user


@pytest.fixture(scope='function')
def admin_user(db, admin_role):
    """
    Create and return a user with admin role.

    Credentials:
        username: admin
        password: adminpass123
        email: admin@example.com
    """
    user = User(username='admin', email='admin@example.com')
    user.set_password('adminpass123')
    user.roles.append(admin_role)
    db.session.add(user)
    db.session.commit()
    return user


# ============================================================================
# Authenticated Client Fixtures
# ============================================================================

@pytest.fixture(scope='function')
def auth_client(client, regular_user):
    """
    Provide a test client authenticated as a regular user.

    Automatically logs in the regular_user before test execution.
    """
    client.post('/login', data={
        'username': 'testuser',
        'password': 'password123'
    }, follow_redirects=True)
    return client


@pytest.fixture(scope='function')
def regular_client(client, regular_user):
    """
    Provide a test client authenticated as a regular user (alias for auth_client).

    Automatically logs in the regular_user before test execution.
    """
    client.post('/login', data={
        'username': 'testuser',
        'password': 'password123'
    }, follow_redirects=True)
    return client


@pytest.fixture(scope='function')
def inventory_client(client, inventory_user):
    """
    Provide a test client authenticated as a inventory.

    Automatically logs in the inventory_user before test execution.
    """
    client.post('/login', data={
        'username': 'inventory',
        'password': 'invpass123'
    }, follow_redirects=True)
    return client


@pytest.fixture(scope='function')
def admin_client(client, admin_user):
    """
    Provide a test client authenticated as an admin.

    Automatically logs in the admin_user before test execution.
    """
    client.post('/login', data={
        'username': 'admin',
        'password': 'adminpass123'
    }, follow_redirects=True)
    return client


# ============================================================================
# CSRF Fixtures
# ============================================================================

@pytest.fixture(scope='function')
def csrf_app():
    """Create the application with CSRF protection ENABLED."""
    class CsrfConfig(TestConfig):
        WTF_CSRF_ENABLED = True

    test_app = create_app(CsrfConfig)

    with test_app.app_context():
        _db.create_all()
        yield test_app
        _db.session.remove()
        _db.drop_all()
        _db.engine.dispose()


@pytest.fixture(scope='function')
def csrf_client(csrf_app):
    """
    Provide a test client for an app with CSRF protection enabled.
    """
    return csrf_app.test_client()


def extract_csrf_token(response):
    """
    Helper function to extract CSRF token from HTML response.

    Args:
        response: Flask test response object

    Returns:
        str: CSRF token value or None if not found

    Example:
        token = extract_csrf_token(response)
        client.post('/login', data={'csrf_token': token, ...})
    """
    html = response.data.decode('utf-8')
    # Look for input with name="csrf_token"
    import re
    match = re.search(r'name="csrf_token"[^>]*value="([^"]*)"', html)
    if match:
        return match.group(1)
    return None


# ============================================================================
# Mock File Fixtures
# ============================================================================

@pytest.fixture(scope='function')
def mock_image_file():
    """
    Create a mock image file for testing uploads.

    Returns:
        FileStorage: A mock JPEG image file

    Example:
        response = client.post('/post/new', data={
            'portrait': mock_image_file,
            'title': 'Test',
            'content': 'Content'
        })
    """
    from werkzeug.datastructures import FileStorage
    from PIL import Image

    # Create a simple test image
    img = Image.new('RGB', (100, 100), color='red')
    img_bytes = io.BytesIO()
    img.save(img_bytes, format='JPEG')
    img_bytes.seek(0)

    return FileStorage(
        stream=img_bytes,
        filename='test_image.jpg',
        content_type='image/jpeg'
    )


@pytest.fixture(scope='function')
def mock_invalid_file():
    """
    Create a mock invalid file (non-image) for testing upload validation.

    Returns:
        FileStorage: A mock text file
    """
    from werkzeug.datastructures import FileStorage

    file_content = io.BytesIO(b'This is not an image')

    return FileStorage(
        stream=file_content,
        filename='malicious.txt',
        content_type='text/plain'
    )


# ============================================================================
# Context Manager Fixtures
# ============================================================================

@pytest.fixture(scope='function')
def app_context(app):
    """
    Provide an application context for tests that need it.

    Example:
        def test_something(app_context):
            # Code here runs inside app context
            assert current_app.config['TESTING'] is True
    """
    with app.app_context():
        yield


@pytest.fixture(scope='function')
def request_context(app):
    """
    Provide a request context for tests that need it.

    Example:
        def test_something(request_context):
            # Code here runs inside request context
            assert request.method == 'GET'
    """
    with app.test_request_context():
        yield
