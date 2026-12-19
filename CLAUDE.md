# inventorial - Project Context

Flask app with Blueprint architecture, PostgreSQL via SQLAlchemy, Jinja2 + jQuery front end, Gunicorn in Docker.
Structure and conventions come from the flask-site project.

## Coding conventions
- PEP 8, 4-space indent in `app/` (`config.py` uses 2)
- One file per domain in `models/`, `forms/` and `routes/`, exported through that package's `__init__.py`
  - `from app.models import User, Role`
  - `from app.forms import EditUserForm`
- Blueprints are named `<domain>_bp` and registered in `create_app()`
- SQLAlchemy ORM only, no raw SQL in routes
- Secrets and settings come from environment variables through `Config`, never hardcoded
- Log with `current_app.logger`, not `print`
- AJAX endpoints return JSON. CSRF is global; `layout.html` adds the token to every jQuery AJAX call
- Tell the user about results with `flash(message, category)`, or `addFlashMessage(category, message)` from JS.
  Categories: success, info, warning, danger

## Access control
- `@login_required` on every authenticated route; anonymous users are redirected to login
- `@require_role('inventory')` or `@require_any_role([...])` from `app.utils`. Admins bypass role checks
- Roles are seeded by `db-init/seed_roles.py`

## Templates and styling
- Extend `layout.html`, pass `current_page` to highlight the nav item
- Form fields go through `templates/macros/fields.html`
- Colors come from the CSS variables in `styles.css`
- Use `<button>` with a clicky class, not styled links:
  `clicky-primary` default, `clicky-success` confirm, `clicky-secondary` cancel, `clicky-draft` save draft, `clicky-danger` delete
- In inline event handlers pass strings with `|tojson` inside a single-quoted attribute, never `'{{ value }}'`

## Uploads
- Check with `validate_image_file()` and `sanitize_filename()`, remove with `delete_uploaded_images()`
- Each domain gets its own folder under `uploads/`, set in `Config` and created in `create_app()`

## Outside services
- `app/utils/jira.py` and `app/utils/craigslist.py` hold all outside requests, always with a timeout
- They raise `JiraError` / `CraigslistError`, whose messages are safe to show to the user
- Tests patch them. No test makes a real request

## Adding a feature
1. Model in `app/models/<domain>.py`, exported in `__init__.py`
2. `flask db migrate -m "..."`, review the file, then `flask db upgrade`. Non-nullable columns on existing tables need a `server_default`
3. Form, blueprint, template, then `css/<domain>.css` and `js/<domain>.js` as needed
4. Register the blueprint in `create_app()` and add a nav item in `layout.html`
5. Tests in the matching `tests/` folder

## Git
- Branches: `enhancement/`, `bugfix/` or `styling/`, then the ticket key and a short description
