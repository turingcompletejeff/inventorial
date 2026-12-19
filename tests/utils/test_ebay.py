"""Tests for the eBay client. No request leaves the machine."""
from unittest.mock import Mock, patch

import pytest
import requests

from app.utils import ebay
from app.utils.ebay import EbayError, search_ebay

POST = 'app.utils.ebay.requests.post'
GET = 'app.utils.ebay.requests.get'
ITEM = {
    'title': 'Oak rocking chair',
    'itemWebUrl': 'https://www.ebay.com/itm/123',
    'price': {'value': '85.00', 'currency': 'USD'},
    'condition': 'Used',
    'image': {'imageUrl': 'https://i.ebayimg.com/1.jpg'},
    'itemLocation': {'city': 'Burlington', 'stateOrProvince': 'VT', 'postalCode': '054**'},
    'itemCreationDate': '2026-12-01T10:00:00.000Z',
    'shortDescription': 'Solid oak'
}


@pytest.fixture(autouse=True)
def clear_token_cache():
    ebay._token_cache.clear()
    yield
    ebay._token_cache.clear()


def reply(status=200, body=None):
    response = Mock(status_code=status, ok=status < 400, text='')
    response.json.return_value = body if body is not None else {}
    return response


def token(value='app-token', expires_in=7200):
    return reply(body={'access_token': value, 'expires_in': expires_in, 'token_type': 'Application Access Token'})


def test_search_request_and_parsing(app):
    with patch(POST, return_value=token()) as post, patch(GET, return_value=reply(body={'itemSummaries': [ITEM]})) as get:
        results = search_ebay('oak chair')

    args, kwargs = post.call_args
    assert args == ('https://api.ebay.com/identity/v1/oauth2/token',)
    assert kwargs['data'] == {'grant_type': 'client_credentials', 'scope': 'https://api.ebay.com/oauth/api_scope'}
    assert kwargs['headers']['Authorization'] == 'Basic ZmFrZS1lYmF5LWlkOmZha2UtZWJheS1zZWNyZXQ='

    args, kwargs = get.call_args
    assert args == ('https://api.ebay.com/buy/browse/v1/item_summary/search',)
    assert kwargs['params'] == {'q': 'oak chair', 'limit': 10}
    assert kwargs['headers']['Authorization'] == 'Bearer app-token'
    assert kwargs['headers']['X-EBAY-C-MARKETPLACE-ID'] == 'EBAY_US'
    assert kwargs['timeout'] == 10

    assert results == [{
        'title': 'Oak rocking chair', 'url': 'https://www.ebay.com/itm/123', 'price': 85.0,
        'location': 'Burlington, VT', 'posted_date': '2026-12-01', 'description': 'Solid oak',
        'condition': 'Used', 'image_url': 'https://i.ebayimg.com/1.jpg'
    }]


def test_sandbox_host(app):
    app.config['EBAY_ENV'] = 'sandbox'
    with patch(POST, return_value=token()) as post, patch(GET, return_value=reply()) as get:
        assert search_ebay('chair') == []
    assert post.call_args.args[0].startswith('https://api.sandbox.ebay.com/')
    assert get.call_args.args[0].startswith('https://api.sandbox.ebay.com/')


def test_token_is_cached(app):
    with patch(POST, return_value=token()) as post, patch(GET, return_value=reply()):
        search_ebay('a')
        search_ebay('b')
    assert post.call_count == 1


def test_expired_token_is_replaced(app):
    with patch(POST, side_effect=[token('old', expires_in=0), token('new')]) as post, \
         patch(GET, return_value=reply()) as get:
        search_ebay('a')
        search_ebay('b')
    assert post.call_count == 2
    assert get.call_args.kwargs['headers']['Authorization'] == 'Bearer new'


def test_rejected_token_is_retried_once(app):
    with patch(POST, side_effect=[token('old'), token('new')]), \
         patch(GET, side_effect=[reply(401), reply(body={'itemSummaries': [ITEM]})]) as get:
        assert len(search_ebay('a')) == 1
    assert get.call_args.kwargs['headers']['Authorization'] == 'Bearer new'


@pytest.mark.parametrize('missing', ['EBAY_CLIENT_ID', 'EBAY_CLIENT_SECRET'])
def test_not_configured(app, missing):
    app.config[missing] = ''
    with patch(POST) as post, pytest.raises(EbayError, match='eBay is not configured'):
        search_ebay('chair')
    post.assert_not_called()


def test_bad_keys(app):
    with patch(POST, return_value=reply(401)), pytest.raises(EbayError, match='rejected the keys'):
        search_ebay('chair')


@pytest.mark.parametrize('status, message', [(403, 'rejected the app token'), (429, 'daily search limit'),
                                             (500, r'error \(500\)')])
def test_search_errors(app, status, message):
    with patch(POST, return_value=token()), patch(GET, return_value=reply(status)), \
         pytest.raises(EbayError, match=message):
        search_ebay('chair')


def test_unreachable(app):
    with patch(POST, side_effect=requests.exceptions.ConnectionError()), pytest.raises(EbayError, match='Could not reach'):
        search_ebay('chair')


def test_items_without_link_or_price(app):
    items = [{**ITEM, 'itemWebUrl': 'javascript:alert(1)'}, {**ITEM, 'price': None, 'image': {'imageUrl': 'http://x'}},
             {'title': 'Bare', 'itemWebUrl': 'https://www.ebay.com/itm/9'}]
    with patch(POST, return_value=token()), patch(GET, return_value=reply(body={'itemSummaries': items})):
        results = search_ebay('chair')
    assert [r['price'] for r in results] == [None, None]
    assert results[0]['image_url'] is None
    assert results[1] == {'title': 'Bare', 'url': 'https://www.ebay.com/itm/9', 'price': None, 'location': None,
                          'posted_date': None, 'description': None, 'condition': None, 'image_url': None}
