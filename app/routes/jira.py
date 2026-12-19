from flask import Blueprint, render_template, request, flash
from flask_login import login_required
from app.models import Listing
from app.utils import require_role
from app.utils.jira import JiraError, default_jql, search_issues

# Create a blueprint for JIRA ticket routes
jira_bp = Blueprint('jira', __name__)

@jira_bp.route('/jira')
@login_required
@require_role('inventory')
def tickets():
    """Tickets that can be turned into listings"""
    jql = request.args.get('jql', '').strip() or default_jql()

    try:
        issues = search_issues(jql)
    except JiraError as e:
        flash(str(e), 'danger')
        issues = []

    keys = [issue['key'] for issue in issues]
    listings = Listing.query.filter(Listing.jira_issue_key.in_(keys)).all() if keys else []

    return render_template('jira_tickets.html',
                         issues=issues,
                         jql=jql,
                         listing_ids={l.jira_issue_key: l.id for l in listings},
                         current_page='jira')
