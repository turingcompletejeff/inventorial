"""Tests for listing and JIRA ticket routes."""
import io
import os
from decimal import Decimal
from unittest.mock import patch

import pytest
from PIL import Image

from app.models import Listing, ListingImage, ListingSource
from app.utils.craigslist import CraigslistError
from app.utils.ebay import EbayError
from app.utils.jira import JiraError

RESULT = {'title': 'Other chair', 'url': 'https://example.com/a', 'price': 40.0, 'location': None, 'posted_date': None}


@pytest.fixture
def listing(db):
    item = Listing(title='Oak chair', condition='Good', jira_issue_key='LA-1', status='ready')
    db.session.add(item)
    db.session.commit()
    return item


def form_data(**overrides):
    return {'title': 'Oak chair', 'condition': 'Good', 'status': 'draft', **overrides}


def photo(name='a.png'):
    stream = io.BytesIO()
    Image.new('RGB', (4, 4)).save(stream, 'PNG')
    stream.seek(0)
    return stream, name, 'image/png'


class TestAccess:
    URLS = ['/listings', '/listings/new', '/listings/1', '/listings/1/edit', '/uploads/listings/a.png', '/jira']

    @pytest.mark.parametrize('url', URLS)
    def test_anonymous_redirected(self, client, url):
        assert '/login' in client.get(url).location

    @pytest.mark.parametrize('url', URLS)
    def test_user_without_role_forbidden(self, auth_client, url):
        assert auth_client.get(url).status_code == 403

    @pytest.mark.parametrize('url', ['/listings/1/quantity', '/listings/1/delete'])
    def test_user_without_role_cannot_post(self, auth_client, url):
        assert auth_client.post(url).status_code == 403


class TestListings:
    def test_filter_and_archived_hidden(self, inventory_client, db, listing):
        db.session.add(Listing(title='Old lamp', status='archived'))
        db.session.commit()
        page = inventory_client.get('/listings').data
        assert b'Oak chair' in page and b'Old lamp' not in page
        page = inventory_client.get('/listings?status=archived').data
        assert b'Oak chair' not in page and b'Old lamp' in page

    def test_create_with_photos(self, inventory_client, app):
        response = inventory_client.post('/listings/new', data=form_data(
            jira_issue_key='la-7', list_price='12.50', images=[photo(), photo('b.png')]))
        listing = Listing.query.one()
        assert response.location == f'/listings/{listing.id}'
        assert (listing.jira_issue_key, listing.list_price) == ('LA-7', Decimal('12.50'))
        assert len(listing.images) == 2
        assert inventory_client.get(f'/uploads/listings/{listing.images[0].filename}').status_code == 200
        assert inventory_client.get(response.location).status_code == 200

    def test_fake_photo_rejected(self, inventory_client):
        response = inventory_client.post('/listings/new', data=form_data(images=(io.BytesIO(b'no'), 'a.png', 'image/png')))
        assert b'valid image' in response.data
        assert Listing.query.count() == 0

    @pytest.mark.parametrize('bad', [{'title': ' '}, {'status': 'gone'}, {'condition': ''}, {'list_price': '-1'},
                                     {'jira_issue_key': 'x/y'},
                                     {'cost': '-1'}, {'quantity_on_hand': '-1'}, {'quantity_on_hand': '1.5'},
                                     {'min_quantity': '5', 'max_quantity': '4'},
                                     {'listings-0-site': 'etsy', 'listings-0-url': 'https://etsy.com/1'},
                                     {'listings-0-site': 'ebay', 'listings-0-url': 'javascript:alert(1)'},
                                     {'listings-0-site': 'ebay'}, {'icon': 'containers/backpack.png'},
                                     {'icon': 'food/nope.png'}])
    def test_invalid_form_not_saved(self, inventory_client, bad):
        assert inventory_client.post('/listings/new', data=form_data(**bad)).status_code == 200
        assert Listing.query.count() == 0

    def test_edit_prefills_and_saves(self, inventory_client, listing):
        assert b'value="Oak chair"' in inventory_client.get(f'/listings/{listing.id}/edit').data
        inventory_client.post(f'/listings/{listing.id}/edit', data=form_data(title='Elm chair', status='sold', sold_price='30'))
        assert (listing.title, listing.sold_price) == ('Elm chair', Decimal('30'))
        assert listing.sold_at is not None

    def test_icon_from_the_items_folder(self, inventory_client, listing):
        page = inventory_client.get(f'/listings/{listing.id}/edit').data.decode()
        assert 'value="food/001_carrot.png"' in page and 'title="carrot"' in page
        inventory_client.post(f'/listings/{listing.id}/edit', data=form_data(icon='food/001_carrot.png'))
        assert listing.icon == 'food/001_carrot.png'
        inventory_client.post(f'/listings/{listing.id}/edit', data=form_data(icon=''))
        assert listing.icon is None

    def test_delete_photo_removes_file(self, inventory_client, app, db, listing):
        path = os.path.join(app.config['LISTING_UPLOAD_FOLDER'], 'x.png')
        open(path, 'wb').close()
        listing.images.append(ListingImage(filename='x.png'))
        db.session.commit()
        assert inventory_client.post(f'/listings/{listing.id}/images/{listing.images[0].id}/delete').json['success']
        assert not os.path.exists(path)

    def test_blank_site_row_uses_names_the_form_reads(self, inventory_client):
        page = inventory_client.get('/listings/new').data
        assert b'name="listings-__index__-site"' in page
        assert b'name="listings-__index__-url"' in page

    def test_stock_cost_and_sites(self, inventory_client):
        # row 1 was removed in the browser, so the numbering has a gap
        url = inventory_client.post('/listings/new', data=form_data(**{
            'cost': '7.25', 'quantity_on_hand': '3', 'quantity_on_order': '', 'min_quantity': '0', 'max_quantity': '10',
            'listings-0-site': 'ebay', 'listings-0-url': 'https://ebay.com/itm/1',
            'listings-2-site': 'facebook', 'listings-2-url': 'https://facebook.com/marketplace/item/2'})).location
        listing = Listing.query.one()
        assert listing.cost == Decimal('7.25')
        assert (listing.quantity_on_hand, listing.quantity_on_order) == (3, 0)
        assert (listing.min_quantity, listing.max_quantity) == (0, 10)
        assert listing.listings == [{'site': 'ebay', 'url': 'https://ebay.com/itm/1'},
                                    {'site': 'facebook', 'url': 'https://facebook.com/marketplace/item/2'}]
        assert b'FB Marketplace' in inventory_client.get(url).data
        assert b'FB Marketplace' in inventory_client.get('/listings').data

        page = inventory_client.get(url + '/edit').data
        assert b'name="listings-1-url"' in page and b'value="https://facebook.com/marketplace/item/2"' in page

        inventory_client.post(url + '/edit', data=form_data())
        assert listing.listings == []


class TestQuantity:
    def change(self, client, listing, change):
        return client.post(f'/listings/{listing.id}/quantity', data={'change': change})

    def test_up_and_down(self, inventory_client, listing):
        assert self.change(inventory_client, listing, 1).json == {'success': True, 'quantity': 1}
        assert self.change(inventory_client, listing, 1).json['quantity'] == 2
        assert self.change(inventory_client, listing, -1).json['quantity'] == 1
        assert listing.quantity_on_hand == 1

    def test_stops_at_zero(self, inventory_client, listing):
        response = self.change(inventory_client, listing, -1)
        assert response.status_code == 400 and response.json['quantity'] == 0
        assert listing.quantity_on_hand == 0

    def test_can_go_over_the_max(self, inventory_client, db, listing):
        listing.quantity_on_hand, listing.max_quantity = 5, 5
        db.session.commit()
        assert self.change(inventory_client, listing, 1).json['quantity'] == 6
        assert self.change(inventory_client, listing, 1).json['quantity'] == 7
        assert self.change(inventory_client, listing, -1).json['quantity'] == 6

    def test_form_can_go_over_the_max(self, inventory_client, listing):
        inventory_client.post(f'/listings/{listing.id}/edit', data=form_data(
            quantity_on_hand='14', min_quantity='4', max_quantity='12'))
        assert (listing.quantity_on_hand, listing.max_quantity) == (14, 12)

    @pytest.mark.parametrize('change', ['', '0', '5', 'x'])
    def test_only_by_one(self, inventory_client, listing, change):
        assert self.change(inventory_client, listing, change).status_code == 400
        assert listing.quantity_on_hand == 0

    def test_missing_listing(self, inventory_client):
        assert inventory_client.post('/listings/9/quantity', data={'change': 1}).status_code == 404


class TestDelete:
    def test_deletes_photos_and_comparables(self, inventory_client, app, db, listing):
        path = os.path.join(app.config['LISTING_UPLOAD_FOLDER'], 'x.png')
        open(path, 'wb').close()
        listing.images.append(ListingImage(filename='x.png'))
        listing.sources.append(ListingSource(title='Other chair', url='https://example.com/a'))
        other = Listing(title='Lamp')
        db.session.add(other)
        db.session.commit()
        assert inventory_client.post(f'/listings/{listing.id}/delete').json == {'success': True}
        assert Listing.query.all() == [other]
        assert ListingImage.query.count() == 0 and ListingSource.query.count() == 0
        assert not os.path.exists(path)

    def test_missing_listing(self, inventory_client):
        assert inventory_client.post('/listings/9/delete').status_code == 404


class TestSources:
    def add(self, client, listing, **data):
        return client.post(f'/listings/{listing.id}/sources', data={
            'url': 'https://example.com/a', 'title': 'Other chair', 'price': '20', **data})

    def test_add_update_and_delete_recalculate(self, inventory_client, listing):
        self.add(inventory_client, listing)
        self.add(inventory_client, listing, url='https://example.com/b', price='40')
        assert listing.suggested_price == Decimal('30')
        self.add(inventory_client, listing, price='60')  # same link, so updated
        assert len(listing.sources) == 2
        assert listing.suggested_price == Decimal('50')
        inventory_client.post(f'/listings/{listing.id}/sources/{listing.sources[0].id}/delete')
        assert listing.suggested_price == Decimal('60')
        inventory_client.post(f'/listings/{listing.id}/sources/delete-all')
        assert listing.sources == [] and listing.suggested_price is None

    def test_script_link_rejected(self, inventory_client, listing):
        response = self.add(inventory_client, listing, url='javascript:alert(1)')
        assert b'form__error' in response.data
        assert ListingSource.query.count() == 0

    def test_source_of_another_listing_not_deleted(self, inventory_client, db, listing):
        self.add(inventory_client, listing)
        assert inventory_client.post(f'/listings/999/sources/{listing.sources[0].id}/delete').status_code == 404
        assert ListingSource.query.count() == 1


class TestResearch:
    @pytest.mark.parametrize('before, after', [('draft', 'ready'), ('listed', 'listed')])
    def test_saves_new_results(self, inventory_client, db, listing, before, after):
        listing.status = before
        db.session.commit()
        with patch('app.routes.listing.search_craigslist', return_value=[RESULT, RESULT]):
            assert inventory_client.post(f'/listings/{listing.id}/research').json['added'] == 1
        assert listing.status == after
        assert listing.listed_at is None
        assert listing.suggested_price == Decimal('40')

    @pytest.mark.parametrize('data, searched', [({}, None), ({'query': '  '}, None),
                                                ({'query': ' oak rocker '}, 'oak rocker')])
    def test_query_defaults_to_title(self, inventory_client, listing, data, searched):
        with patch('app.routes.listing.search_craigslist', return_value=[]) as search:
            inventory_client.post(f'/listings/{listing.id}/research', data=data)
        assert search.call_args.args[0] == (searched or listing.title)

    def test_ebay_search(self, inventory_client, listing):
        with patch('app.routes.listing.search_ebay', return_value=[RESULT]) as ebay, \
             patch('app.routes.listing.search_craigslist') as craigslist:
            response = inventory_client.post(f'/listings/{listing.id}/research', data={'site': 'ebay', 'query': 'rocker'})
        assert response.json['added'] == 1
        ebay.assert_called_once_with('rocker')
        craigslist.assert_not_called()

    def test_unknown_site_rejected(self, inventory_client, listing):
        assert inventory_client.post(f'/listings/{listing.id}/research', data={'site': 'etsy'}).status_code == 400
        assert listing.status == 'ready'

    def test_ebay_error_is_shown(self, inventory_client, listing):
        with patch('app.routes.listing.search_ebay', side_effect=EbayError('eBay is not configured.')):
            response = inventory_client.post(f'/listings/{listing.id}/research', data={'site': 'ebay'})
        assert response.status_code == 502 and response.json['error'] == 'eBay is not configured.'
        assert listing.status == 'ready'

    def test_page_has_search_buttons(self, inventory_client, listing):
        page = inventory_client.get(f'/listings/{listing.id}').data.decode()
        assert 'placeholder="Oak chair"' in page
        assert 'data-site="ebay"' in page and 'facebook.com/marketplace/search' in page

    @pytest.mark.parametrize('error, code', [(CraigslistError('down'), 502), (RuntimeError('bug'), 500)])
    def test_failure_restores_status(self, inventory_client, listing, error, code):
        with patch('app.routes.listing.search_craigslist', side_effect=error):
            assert inventory_client.post(f'/listings/{listing.id}/research').status_code == code
        assert listing.status == 'ready'


class TestJira:
    ISSUE = {'key': 'LA-1', 'fields': {'summary': 'Sell chair', 'status': {'name': 'To Do'}, 'created': '2026-01-02T00:00:00',
             'description': {'type': 'doc', 'content': [{'type': 'paragraph', 'content': [{'type': 'text', 'text': 'Oak'}]}]}}}

    def test_tickets_link_to_existing_listing(self, inventory_client, listing):
        other = {**self.ISSUE, 'key': 'LA-2'}
        with patch('app.routes.jira.search_issues', return_value=[self.ISSUE, other]):
            page = inventory_client.get('/jira').data.decode()
        assert f'/listings/{listing.id}' in page
        assert 'issue_key=LA-2' in page and 'issue_key=LA-1' not in page

    def test_jira_error_is_shown(self, inventory_client):
        with patch('app.routes.jira.search_issues', side_effect=JiraError('JIRA rejected the login.')):
            response = inventory_client.get('/jira')
        assert response.status_code == 200 and b'JIRA rejected the login.' in response.data

    def test_new_listing_prefilled_from_ticket(self, inventory_client):
        with patch('app.routes.listing.get_issue', return_value=self.ISSUE):
            page = inventory_client.get('/listings/new?issue_key=LA-1').data
        assert b'value="Sell chair"' in page and b'value="LA-1"' in page and b'Oak' in page

    def sell(self, client, listing):
        return client.post(f'/listings/{listing.id}/edit', follow_redirects=True,
                           data=form_data(jira_issue_key='LA-1', status='sold', sold_price='1250'))

    def test_write_back_is_off_by_default(self, inventory_client, listing):
        with patch('app.routes.listing.add_comment') as comment:
            self.sell(inventory_client, listing)
        comment.assert_not_called()

    def test_write_back_comments_once(self, inventory_client, app, listing):
        app.config['JIRA_WRITE_BACK'] = True
        with patch('app.routes.listing.add_comment') as comment:
            self.sell(inventory_client, listing)
            self.sell(inventory_client, listing)
        comment.assert_called_once_with('LA-1', 'Sold for $1,250.00.')

    def test_write_back_failure_keeps_listing(self, inventory_client, app, listing):
        app.config['JIRA_WRITE_BACK'] = True
        with patch('app.routes.listing.add_comment', side_effect=JiraError('JIRA took too long to respond.')):
            response = self.sell(inventory_client, listing)
        assert b'was not updated' in response.data
        assert listing.status == 'sold'
