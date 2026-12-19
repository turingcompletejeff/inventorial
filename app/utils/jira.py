"""Small client for the JIRA Cloud REST API."""
import re
import requests
from flask import current_app

ISSUE_KEY = re.compile(r'[A-Z][A-Z0-9_]*-[0-9]+')
BLOCK_NODES = {'paragraph', 'heading', 'listItem', 'codeBlock', 'blockquote', 'tableRow', 'rule'}


class JiraError(Exception):
    """A JIRA request failed. The message is safe to show to the user."""


def _request(method, path, **kwargs):
    config = current_app.config
    if not all(config.get(k) for k in ('JIRA_SITE_URL', 'JIRA_EMAIL', 'JIRA_API_TOKEN')):
        raise JiraError('JIRA is not configured. Set JIRA_SITE_URL, JIRA_EMAIL and JIRA_API_TOKEN.')

    base_url = config['JIRA_SITE_URL']
    if config['JIRA_CLOUD_ID']:
        base_url = f"https://api.atlassian.com/ex/jira/{config['JIRA_CLOUD_ID']}"

    try:
        response = requests.request(
            method, f"{base_url}/rest/api/3/{path}",
            auth=(config['JIRA_EMAIL'], config['JIRA_API_TOKEN']),
            headers={'Accept': 'application/json'},
            timeout=config['JIRA_TIMEOUT'],
            **kwargs
        )
    except requests.exceptions.Timeout:
        raise JiraError('JIRA took too long to respond.')
    except requests.exceptions.RequestException as e:
        current_app.logger.error(f'JIRA request failed: {e}')
        raise JiraError('Could not reach JIRA. Check JIRA_SITE_URL.')

    if response.status_code == 401 and 'scope does not match' in response.text:
        raise JiraError('The JIRA token is missing a scope. It needs read:jira-work, and write:jira-work to comment.')
    # JIRA can treat a bad token as an anonymous user and answer 200 with no results
    login_failed = 'AUTHENTICATED_FAILED' in response.headers.get('X-Seraph-LoginReason', '')
    if response.status_code == 401 or login_failed:
        raise JiraError('JIRA rejected the login. Check JIRA_EMAIL and JIRA_API_TOKEN, and set JIRA_CLOUD_ID for a service account.')
    if response.status_code == 403:
        raise JiraError('Your JIRA account does not have permission to do that.')
    if response.status_code == 404:
        raise JiraError('JIRA could not find that. Check the ticket key and JIRA_SITE_URL.')
    if not response.ok:
        current_app.logger.error(f'JIRA returned {response.status_code}: {response.text[:500]}')
        raise JiraError(f'JIRA returned an error ({response.status_code}). {_error_detail(response)}'.strip())

    try:
        return response.json()
    except ValueError:
        raise JiraError('JIRA sent a response that could not be read. Check JIRA_SITE_URL.')

def _error_detail(response):
    try:
        return ' '.join(response.json().get('errorMessages') or [])
    except (ValueError, AttributeError):
        return ''

def _issue_path(issue_key):
    if not ISSUE_KEY.fullmatch(issue_key):
        raise JiraError(f'{issue_key} is not a valid ticket key.')
    return f'issue/{issue_key}'

def default_jql():
    """Tickets waiting to be turned into listings."""
    config = current_app.config
    clauses = []
    for field, key in (('project', 'JIRA_PROJECT'), ('status', 'JIRA_TODO_STATUS'), ('labels', 'JIRA_LABEL')):
        value = config[key].replace('\\', '\\\\').replace('"', '\\"')
        clauses.append(f'{field} = "{value}"')
    return ' AND '.join(clauses) + ' ORDER BY created DESC'

def search_issues(jql, max_results=50):
    data = _request('POST', 'search/jql', json={
        'jql': jql,
        'maxResults': max_results,
        'fields': ['summary', 'status', 'created']
    })
    return data.get('issues', [])

def get_issue(issue_key):
    return _request('GET', _issue_path(issue_key), params={'fields': 'summary,description,status'})

def add_comment(issue_key, text):
    body = {'type': 'doc', 'version': 1, 'content': [
        {'type': 'paragraph', 'content': [{'type': 'text', 'text': text}]}]}
    return _request('POST', f'{_issue_path(issue_key)}/comment', json={'body': body})

def document_to_text(node):
    """Flatten JIRA's rich text document format to plain text."""
    def walk(n):
        if not isinstance(n, dict):
            return ''
        if n.get('type') == 'text':
            return n.get('text', '')
        if n.get('type') == 'hardBreak':
            return '\n'
        inner = ''.join(walk(child) for child in n.get('content') or [])
        return inner.rstrip('\n') + '\n' if n.get('type') in BLOCK_NODES else inner
    return walk(node).strip()
