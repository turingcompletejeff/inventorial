"""Tests for the Listing models."""
from decimal import Decimal

import pytest

from app.models import Listing, ListingSource


def test_status_stamps_dates_once(db):
    listing = Listing(title='Chair', status='ready')
    assert listing.set_status('listed') is True
    stamped = listing.listed_at
    assert stamped is not None
    assert listing.set_status('listed') is False
    assert listing.listed_at == stamped
    assert listing.set_status('sold') is True
    assert listing.sold_at is not None


@pytest.mark.parametrize('on_hand, minimum, status, found', [
    (1, 2, 'draft', True),
    (0, 1, 'sold', True),
    (2, 2, 'draft', False),  # at the min is enough
    (9, 2, 'draft', False),
    (0, None, 'draft', False),  # no min set
    (0, 0, 'draft', False),
    (0, 5, 'archived', False),
])
def test_below_min(db, on_hand, minimum, status, found):
    db.session.add(Listing(title='Eggs', quantity_on_hand=on_hand, min_quantity=minimum, max_quantity=5, status=status))
    db.session.commit()
    assert Listing.below_min().count() == found


def test_unknown_status_rejected(db):
    with pytest.raises(ValueError):
        Listing(title='Chair').set_status('gone')


def test_prices_ignore_sources_without_one(db):
    listing = Listing(title='Chair')
    for i, price in enumerate([Decimal('10.00'), None, Decimal('25.01')]):
        listing.sources.append(ListingSource(title='x', url=f'https://example.com/{i}', price=price))
    listing.recalculate_prices()
    assert (listing.price_min, listing.price_max) == (Decimal('10.00'), Decimal('25.01'))
    assert listing.suggested_price == Decimal('17.50')

    listing.sources.clear()
    listing.recalculate_prices()
    assert listing.price_min is listing.price_max is listing.suggested_price is None


def test_sources_sorted_by_price_with_unpriced_last(db):
    listing = Listing(title='Chair')
    for i, price in enumerate([None, 30, 10]):
        listing.sources.append(ListingSource(title='x', url=f'https://example.com/{i}', price=price))
    db.session.add(listing)
    db.session.commit()
    assert [s.price for s in listing.sources] == [10, 30, None]


def test_set_listings_keeps_extra_info(db):
    listing = Listing(title='Chair', listings=[{'site': 'ebay', 'url': 'https://ebay.com/1', 'views': 9},
                                               {'site': 'craigslist', 'url': 'https://example.com/2'}])
    listing.set_listings([{'site': 'ebay', 'url': 'https://ebay.com/1'}, {'site': 'facebook', 'url': 'https://fb.com/3'}])
    assert listing.listings == [{'site': 'ebay', 'url': 'https://ebay.com/1', 'views': 9},
                                {'site': 'facebook', 'url': 'https://fb.com/3'}]
