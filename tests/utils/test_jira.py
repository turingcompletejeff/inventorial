"""Tests for the JIRA client. No request leaves the machine."""
from unittest.mock import Mock, patch

import pytest
import requests

from app.utils.jira import JiraError, add_comment, default_jql, document_to_text, get_issue, search_issues

REQUEST = 'app.utils.jira.requests.request'


def reply(status=200, body=None, headers=None, text=''):
    response = Mock(status_code=status, ok=status < 400, headers=headers or {}, text=text)
    response.json.return_value = body if body is not None else {}
    return response


def test_search_request(app):
    with patch(REQUEST, return_value=reply(body={'issues': [{'key': 'LA-1'}]})) as request:
        assert search_issues('project = X') == [{'key': 'LA-1'}]
    args, kwargs = request.call_args
    assert args == ('POST', 'https://jira.test/rest/api/3/search/jql')
    assert kwargs['json']['jql'] == 'project = X'
    assert kwargs['auth'] == ('jira@example.com', 'fake-token')
    assert kwargs['timeout'] == 10


def test_cloud_id_uses_gateway(app):
    app.config['JIRA_CLOUD_ID'] = 'abc'
    with patch(REQUEST, return_value=reply()) as request:
        get_issue('LA-1')
    assert request.call_args.args == ('GET', 'https://api.atlassian.com/ex/jira/abc/rest/api/3/issue/LA-1')


def test_comment_request(app):
    with patch(REQUEST, return_value=reply(201)) as request:
        add_comment('LA-1', 'Sold.')
    args, kwargs = request.call_args
    assert args == ('POST', 'https://jira.test/rest/api/3/issue/LA-1/comment')
    assert kwargs['json']['body']['content'][0]['content'][0]['text'] == 'Sold.'


def test_default_jql_uses_and_escapes_config(app):
    app.config['JIRA_PROJECT'] = 'my "shop"'
    assert default_jql() == (
        'project = "my \\"shop\\"" AND status = "TO DO" AND labels = "LISTING" ORDER BY created DESC')


@pytest.mark.parametrize('response, message', [
    (reply(401), 'rejected the login'),
    (reply(401, text='Unauthorized; scope does not match'), 'missing a scope'),
    (reply(200, {'issues': []}, {'X-Seraph-LoginReason': 'AUTHENTICATED_FAILED'}), 'rejected the login'),
    (reply(403), 'permission'),
    (reply(404), 'could not find'),
    (reply(400, {'errorMessages': ['Bad JQL']}), 'Bad JQL'),
])
def test_error_replies(app, response, message):
    with patch(REQUEST, return_value=response), pytest.raises(JiraError, match=message):
        search_issues('x')


@pytest.mark.parametrize('error, message', [
    (requests.exceptions.ReadTimeout(), 'too long'),
    (requests.exceptions.ConnectionError(), 'Could not reach'),
])
def test_network_errors(app, error, message):
    with patch(REQUEST, side_effect=error), pytest.raises(JiraError, match=message):
        search_issues('x')


def test_not_configured(app):
    app.config['JIRA_API_TOKEN'] = None
    with patch(REQUEST) as request, pytest.raises(JiraError, match='not configured'):
        search_issues('x')
    request.assert_not_called()


@pytest.mark.parametrize('key', ['../../myself', 'LA-1/comment', 'LA-1\n', 'nope'])
def test_bad_issue_key_never_sent(app, key):
    with patch(REQUEST) as request, pytest.raises(JiraError, match='not a valid'):
        get_issue(key)
    request.assert_not_called()


def test_document_to_text():
    text = lambda value: {'type': 'text', 'text': value}
    document = {'type': 'doc', 'content': [
        {'type': 'paragraph', 'content': [text('Oak '), text('table')]},
        {'type': 'bulletList', 'content': [
            {'type': 'listItem', 'content': [{'type': 'paragraph', 'content': [text('one')]}]},
            {'type': 'listItem', 'content': [{'type': 'paragraph', 'content': [text('two')]}]}]}]}
    assert document_to_text(document) == 'Oak table\none\ntwo'
    assert document_to_text(None) == ''
