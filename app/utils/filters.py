from datetime import datetime
from zoneinfo import ZoneInfo
from flask import current_app

def localtime(value, tz=None):
    """
    Convert a UTC datetime to local time zone string.
    """
    if value is None:
        return ""
    tz = tz or current_app.config.get("TIMEZONE", "UTC")
    return value.astimezone(ZoneInfo(tz)).strftime("%Y-%m-%d %H:%M")

def currency(value):
    """Format a number as dollars."""
    return "" if value is None else f"${value:,.2f}"

def site_name(key):
    """Display name for a site an item is listed on."""
    from app.models import LISTING_SITES
    return LISTING_SITES.get(key, key)

def register_filters(app):
    app.add_template_filter(localtime)
    app.add_template_filter(currency)
    app.add_template_filter(site_name)
