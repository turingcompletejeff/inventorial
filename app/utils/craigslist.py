"""Craigslist search, used to find comparables for a listing."""
import logging
import re
import time
from urllib.parse import quote_plus, urljoin

import requests
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

BASE_URLS = {
    'vermont': 'https://vermont.craigslist.org',
    'newhampshire': 'https://nh.craigslist.org',
    'boston': 'https://boston.craigslist.org'
}
HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
    'Accept-Language': 'en-US,en;q=0.5'
}
REQUEST_TIMEOUT = 10
DELAY_SECONDS = 1  # be polite between detail pages
TIME_BUDGET = 80  # stop reading detail pages before gunicorn's 120s worker timeout
MEASUREMENT_WORDS = re.compile(r'dimension|size|measurement|"|\b(inches|feet|cm|mm)\b', re.IGNORECASE)


class CraigslistError(Exception):
    """The search could not be run. The message is safe to show to the user."""


def search_craigslist(query, region='vermont', max_results=10):
    """Return a list of dicts matching the ListingSource columns."""
    deadline = time.monotonic() + TIME_BUDGET
    base_url = BASE_URLS.get(region, BASE_URLS['vermont'])
    session = requests.Session()
    session.headers.update(HEADERS)

    try:
        response = session.get(f'{base_url}/search/sss?query={quote_plus(query)}&sort=rel', timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
    except requests.exceptions.RequestException as e:
        logger.error(f'Craigslist search failed: {e}')
        raise CraigslistError('Could not search Craigslist. Please try again later.')

    results = []
    for element in _find_results(BeautifulSoup(response.content, 'html.parser'))[:max_results]:
        result = _parse_result(element, base_url)
        if not result:
            continue
        if time.monotonic() < deadline:
            time.sleep(DELAY_SECONDS)
            result.update(_fetch_details(session, result['url']))
        results.append(result)
    return results

def _find_results(soup):
    # Craigslist has used several class names over time
    return (soup.select('li.cl-static-search-result') or
            soup.select('li.result-row') or
            soup.find_all('li', class_=re.compile(r'search-result')))

def _text(element):
    return element.get_text(' ', strip=True) if element else None

def _parse_result(element, base_url):
    link = element.select_one('a.posting-title, a.titlestring, a[href*="/d/"]') or element.find('a', href=True)
    if not link or not link.get('href'):
        return None

    title = _text(element.select_one('.title, .titlestring, .label, h3')) or _text(link)
    url = urljoin(base_url, link['href'])
    if not title or not url.startswith(('http://', 'https://')):
        return None

    date = element.select_one('time, .date, [datetime]')
    return {
        'title': title,
        'url': url,
        'price': parse_price(_text(element.select_one('.priceinfo, .price, [class*="price"]'))),
        'location': _text(element.select_one('.location, .meta, [class*="location"]')),
        'posted_date': (date.get('datetime') or _text(date)) if date else None
    }

def parse_price(text):
    match = re.search(r'\d[\d,]*(?:\.\d{1,2})?', text or '')
    return float(match.group().replace(',', '')) if match else None

def _fetch_details(session, url):
    """Read a posting's own page. A posting that fails to load still counts, without details."""
    details = {'description': None, 'condition': None, 'measurements': None, 'image_url': None}
    try:
        response = session.get(url, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
    except requests.exceptions.RequestException as e:
        logger.warning(f'Could not load posting {url}: {e}')
        return details

    soup = BeautifulSoup(response.content, 'html.parser')

    body = soup.find('section', id='postingbody')
    if body:
        for qr in body.select('.print-qrcode-container'):
            qr.decompose()
        details['description'] = _text(body)

    for element in soup.select('.attrgroup > *'):
        text = _text(element) or ''
        condition = re.search(r'condition:\s*(.+)', text, re.IGNORECASE)
        if condition:
            details['condition'] = condition.group(1).title()
        elif MEASUREMENT_WORDS.search(text):
            details['measurements'] = text

    image = soup.select_one('.slide img, .gallery img') or soup.find('img', src=re.compile(r'images\.craigslist\.org'))
    if image and (image.get('src') or '').startswith('https://'):
        details['image_url'] = image['src']
    return details
