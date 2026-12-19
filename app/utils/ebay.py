"""eBay Browse API search, used to find comparables for a listing.

Uses an application token from the client credentials grant, so no eBay user has to sign in.
https://developer.ebay.com/api-docs/buy/browse/resources/item_summary/methods/search
"""
import base64
import threading
import time

import requests
from flask import current_app

API_HOSTS = {
    'production': 'https://api.ebay.com',
    'sandbox': 'https://api.sandbox.ebay.com'
}
# The same scope string is used for sandbox and production
SCOPE = 'https://api.ebay.com/oauth/api_scope'
TOKEN_MARGIN = 60  # seconds: get a new token a little before eBay says the old one expires

# One app token per keyset, shared by every request in this worker
_token_cache = {}
_token_lock = threading.Lock()


class EbayError(Exception):
    """The search could not be run. The message is safe to show to the user."""


def is_configured():
    config = current_app.config
    return bool(config.get('EBAY_CLIENT_ID') and config.get('EBAY_CLIENT_SECRET'))

def search_ebay(query, max_results=10):
    """Return a list of dicts matching the ListingSource columns."""
    if not is_configured():
        raise EbayError('eBay is not configured. Set EBAY_CLIENT_ID and EBAY_CLIENT_SECRET in .env, then restart the app.')

    params = {'q': query, 'limit': max_results}
    response = _search(params)
    if response.status_code == 401:
        # The token was revoked or expired early: get a fresh one once
        _clear_token()
        response = _search(params)

    if response.status_code in (401, 403):
        raise EbayError('eBay rejected the app token. Check that the keyset is enabled for the Browse API.')
    if response.status_code == 429:
        raise EbayError('eBay says the daily search limit was reached. Try again tomorrow.')
    if not response.ok:
        current_app.logger.error(f'eBay search returned {response.status_code}: {response.text[:500]}')
        raise EbayError(f'eBay returned an error ({response.status_code}). Please try again later.')

    try:
        items = response.json().get('itemSummaries') or []
    except (ValueError, AttributeError):
        raise EbayError('eBay sent a response that could not be read.')
    return [result for result in (_parse_item(item) for item in items) if result]

def _search(params):
    config = current_app.config
    try:
        return requests.get(
            f'{_host()}/buy/browse/v1/item_summary/search',
            params=params,
            headers={
                'Authorization': f'Bearer {_get_token()}',
                'X-EBAY-C-MARKETPLACE-ID': config['EBAY_MARKETPLACE'],
                'Accept': 'application/json'
            },
            timeout=config['EBAY_TIMEOUT']
        )
    except requests.exceptions.Timeout:
        raise EbayError('eBay took too long to respond.')
    except requests.exceptions.RequestException as e:
        current_app.logger.error(f'eBay search failed: {e}')
        raise EbayError('Could not reach eBay. Please try again later.')

def _host():
    return API_HOSTS.get(current_app.config['EBAY_ENV'], API_HOSTS['production'])

def _cache_key():
    config = current_app.config
    return (config['EBAY_ENV'], config['EBAY_CLIENT_ID'])

def _clear_token():
    with _token_lock:
        _token_cache.pop(_cache_key(), None)

def _get_token():
    """Return a cached app token, or ask eBay for a new one."""
    key = _cache_key()
    with _token_lock:
        cached = _token_cache.get(key)
        if cached and cached['expires_at'] > time.monotonic():
            return cached['token']

        config = current_app.config
        credentials = base64.b64encode(f"{config['EBAY_CLIENT_ID']}:{config['EBAY_CLIENT_SECRET']}".encode()).decode()
        try:
            response = requests.post(
                f'{_host()}/identity/v1/oauth2/token',
                headers={'Authorization': f'Basic {credentials}',
                         'Content-Type': 'application/x-www-form-urlencoded'},
                data={'grant_type': 'client_credentials', 'scope': SCOPE},
                timeout=config['EBAY_TIMEOUT']
            )
        except requests.exceptions.Timeout:
            raise EbayError('eBay took too long to respond.')
        except requests.exceptions.RequestException as e:
            current_app.logger.error(f'eBay token request failed: {e}')
            raise EbayError('Could not reach eBay. Please try again later.')

        if response.status_code in (400, 401):
            current_app.logger.error(f'eBay token request returned {response.status_code}: {response.text[:500]}')
            raise EbayError(f"eBay rejected the keys. Check EBAY_CLIENT_ID, EBAY_CLIENT_SECRET and that EBAY_ENV "
                            f"({config['EBAY_ENV']}) matches the keyset.")
        if not response.ok:
            current_app.logger.error(f'eBay token request returned {response.status_code}: {response.text[:500]}')
            raise EbayError(f'eBay returned an error ({response.status_code}) when signing in. Please try again later.')

        try:
            body = response.json()
            token = body['access_token']
            expires_in = int(body.get('expires_in', 7200))
        except (ValueError, KeyError, TypeError):
            raise EbayError('eBay sent a sign-in response that could not be read.')

        _token_cache[key] = {'token': token, 'expires_at': time.monotonic() + max(expires_in - TOKEN_MARGIN, 0)}
        return token

def _parse_item(item):
    title = item.get('title')
    url = item.get('itemWebUrl') or ''
    if not title or not url.startswith('https://'):
        return None

    price = None
    try:
        price = float(item['price']['value'])
    except (KeyError, TypeError, ValueError):
        pass

    place = item.get('itemLocation') or {}
    location = ', '.join(p for p in (place.get('city'), place.get('stateOrProvince')) if p) or place.get('postalCode')
    image = (item.get('image') or {}).get('imageUrl') or ''
    created = item.get('itemCreationDate') or ''
    return {
        'title': title,
        'url': url,
        'price': price,
        'location': location or None,
        'posted_date': created[:10] or None,
        'description': item.get('shortDescription'),
        'condition': item.get('condition'),
        'image_url': image if image.startswith('https://') else None
    }
