"""Tests for the Craigslist search, against saved markup."""
from unittest.mock import Mock, patch

import pytest
import requests

from app.utils.craigslist import CraigslistError, parse_price, search_craigslist

SEARCH = b'''<ol>
<li class="cl-static-search-result" title="Oak table"><a href="https://vermont.craigslist.org/d/oak/1.html">
  <div class="title">Oak table</div><div class="details"><div class="price">$1,250</div><div class="location">Barre</div></div></a></li>
<li class="cl-static-search-result"><a href="/d/pine/2.html"><div class="title">Pine table</div></a></li>
<li class="cl-static-search-result"><a href="javascript:alert(1)"><div class="title">Bad</div></a></li>
</ol>'''
POSTING = b'''<section id="postingbody"><div class="print-qrcode-container">QR</div>Solid oak</section>
<p class="attrgroup"><span>condition: <b>like new</b></span><span>size / dimensions: <b>60 x 30</b></span></p>
<div class="gallery"><img src="https://images.craigslist.org/a.jpg"></div>'''


def page(content):
    return Mock(content=content)


@pytest.fixture(autouse=True)
def no_delay():
    with patch('app.utils.craigslist.time.sleep'):
        yield


def test_search_reads_results_and_details():
    with patch('app.utils.craigslist.requests.Session.get',
               side_effect=[page(SEARCH), page(POSTING), requests.exceptions.ConnectionError()]):
        oak, pine = search_craigslist('table')
    assert oak == {'title': 'Oak table', 'url': 'https://vermont.craigslist.org/d/oak/1.html', 'price': 1250.0,
                   'location': 'Barre', 'posted_date': None, 'description': 'Solid oak', 'condition': 'Like New',
                   'measurements': 'size / dimensions: 60 x 30', 'image_url': 'https://images.craigslist.org/a.jpg'}
    assert pine['url'] == 'https://vermont.craigslist.org/d/pine/2.html'
    assert pine['price'] is None and pine['description'] is None


def test_failed_search_raises():
    with patch('app.utils.craigslist.requests.Session.get', side_effect=requests.exceptions.ConnectionError()):
        with pytest.raises(CraigslistError):
            search_craigslist('table')


@pytest.mark.parametrize('text, price', [('$1,250', 1250), ('$5.50', 5.5), ('free', None), (None, None)])
def test_parse_price(text, price):
    assert parse_price(text) == price
