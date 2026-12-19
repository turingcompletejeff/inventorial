# inventorial
Inventory tracker for items, their costs, and their online listings.

Built on the structure and conventions of flask-site: Flask, SQLAlchemy, PostgreSQL, Jinja2 and jQuery, run in Docker.

## Getting started

Needs Docker with the compose plugin. On Ubuntu or WSL: `sudo apt-get install docker-compose-v2 docker-buildx`.

1. Copy `.env.example` to `.env` and fill in `DB_PASSWORD` and `SECRET_KEY`.
2. Start the app and database. Migrations run on startup.
   ```
   docker compose up --build
   ```
3. Register an account at http://localhost:8001/register.
4. Seed the roles and make yourself an admin.
   ```
   docker compose exec inventorial python db-init/seed_roles.py --admin <username>
   ```
5. Set `REGISTRATION_ENABLED=False` in `.env` and run `docker compose up -d` again if you don't want open sign-ups.

## JIRA

Set `JIRA_SITE_URL`, `JIRA_EMAIL` and `JIRA_API_TOKEN` in `.env`, then open **jira tickets** in the sidebar.
It lists tickets matching `JIRA_PROJECT`, `JIRA_TODO_STATUS` and `JIRA_LABEL`, and each can become a listing.
With `JIRA_WRITE_BACK=True`, the ticket gets a comment when its item is listed or sold. It is off by default.

## Comparables

A listing's page searches Craigslist (`CRAIGSLIST_REGION`) or eBay for comparables. The search box defaults to the title.
For eBay, create a keyset at https://developer.ebay.com/my/keys and set `EBAY_CLIENT_ID` (App ID) and
`EBAY_CLIENT_SECRET` (Cert ID) in `.env`, with `EBAY_ENV=sandbox` for a sandbox keyset. Then run `docker compose up -d` again.
eBay results are active listings, so their prices are asking prices, not sold prices.
Facebook Marketplace can't be searched from the app, so its button opens Facebook's own search in a new tab.

## Project structure

```
app/
  __init__.py    create_app() factory, extensions, blueprint registration
  models/        one file per domain, exported from __init__.py
  forms/         WTForms classes, one file per domain
  routes/        one blueprint per file
  utils/         role decorators, upload validation, image cleanup, pagination, filters
  templates/     Jinja2, all extending layout.html
  static/        css, jQuery scripts, images
config.py        Config class, read from environment variables
db-init/         seed script
migrations/      Alembic migrations (the only source of the schema)
tests/           pytest, in-memory SQLite
```

## Tests

```
docker compose run --rm --no-deps -e TESTING=true inventorial python -m pytest
```

Coding conventions and the steps for adding a feature are in [CLAUDE.md](CLAUDE.md).
