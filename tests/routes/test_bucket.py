"""Tests for the rooms dashboard and bucket routes."""
import json

import pytest

from app.models import Bucket, Listing


def rect(**overrides):
    return {'label': 'Kitchen', 'color': '#A5D6A7', 'x': 2, 'y': 3, 'width': 10, 'height': 8, 'parent_id': '',
            **overrides}


@pytest.fixture
def kitchen(db):
    room = Bucket(label='Kitchen', color='#a5d6a7', x=2, y=3, width=20, height=15)
    db.session.add(room)
    db.session.commit()
    return room


@pytest.fixture
def cabinet(db, kitchen):
    space = Bucket(label='Cabinet', x=4, y=5, width=6, height=6, parent=kitchen)
    db.session.add(space)
    db.session.commit()
    return space


class TestAccess:
    PAGES = ['/rooms']
    ACTIONS = ['/buckets', '/buckets/1', '/buckets/1/delete', '/listings/1/bucket']

    @pytest.mark.parametrize('url', PAGES)
    def test_anonymous_redirected(self, client, url):
        assert '/login' in client.get(url).location

    @pytest.mark.parametrize('url', ACTIONS)
    def test_anonymous_post_redirected(self, client, url):
        assert '/login' in client.post(url).location

    @pytest.mark.parametrize('url', PAGES)
    def test_user_without_role_forbidden(self, auth_client, url):
        assert auth_client.get(url).status_code == 403

    @pytest.mark.parametrize('url', ACTIONS)
    def test_user_without_role_cannot_post(self, auth_client, url):
        assert auth_client.post(url).status_code == 403


class TestRoomsPage:
    def test_page_has_buckets_and_items(self, inventory_client, db, cabinet):
        db.session.add_all([Listing(title='Toaster', bucket=cabinet), Listing(title='Old lamp', status='archived')])
        db.session.commit()
        page = inventory_client.get(f'/rooms?bucket={cabinet.id}').data.decode()
        data = json.loads(page.split('<script id="rooms-data" type="application/json">')[1].split('</script>')[0])
        assert [b['label'] for b in data['buckets']] == ['Kitchen', 'Cabinet']
        assert data['items'] == [{'id': 1, 'title': 'Toaster', 'status': 'draft', 'quantity': 0,
                                  'bucket_id': cabinet.id}]
        assert f'data-selected="{cabinet.id}"' in page
        assert 'href="/rooms"' in page

    def test_labels_cannot_break_out_of_the_data(self, inventory_client, db):
        db.session.add(Bucket(label='</script><b>x', x=0, y=0, width=1, height=1))
        db.session.commit()
        assert b'</script><b>x' not in inventory_client.get('/rooms').data


class TestSaveBucket:
    def test_create(self, inventory_client):
        response = inventory_client.post('/buckets', data=rect())
        assert response.status_code == 200
        bucket = Bucket.query.one()
        assert response.json['bucket'] == bucket.to_dict()
        assert (bucket.label, bucket.color, bucket.x, bucket.width, bucket.parent_id) == ('Kitchen', '#a5d6a7', 2, 10, None)
        assert response.json['buckets'] == [bucket.to_dict()]

    def test_create_inside(self, inventory_client, kitchen):
        response = inventory_client.post('/buckets', data=rect(label='Fridge', parent_id=kitchen.id))
        assert response.json['bucket']['parent_id'] == kitchen.id
        assert [b.label for b in kitchen.children] == ['Fridge']

    @pytest.mark.parametrize('bad', [{'label': ' '}, {'color': 'red'}, {'color': '#12345'}, {'x': '-1'},
                                     {'width': '0'}, {'height': 'tall'}, {'x': '75', 'width': '10'},
                                     {'y': '45', 'height': '10'}, {'parent_id': '99'}, {'label': 'x' * 101}])
    def test_invalid_not_saved(self, inventory_client, bad):
        response = inventory_client.post('/buckets', data=rect(**bad))
        assert response.status_code == 400
        assert response.json['error']
        assert Bucket.query.count() == 0

    def test_move_brings_whats_inside(self, inventory_client, kitchen, cabinet):
        response = inventory_client.post(f'/buckets/{kitchen.id}', data=rect(x=12, y=0, width=20, height=15))
        assert response.status_code == 200
        assert (kitchen.x, kitchen.y) == (12, 0)
        assert (cabinet.x, cabinet.y) == (14, 2)
        assert {b['id']: b['x'] for b in response.json['buckets']} == {kitchen.id: 12, cabinet.id: 14}

    def test_move_out_of_parent(self, inventory_client, kitchen, cabinet):
        inventory_client.post(f'/buckets/{cabinet.id}', data=rect(label='Cabinet', x=40, y=30, width=6, height=6))
        assert cabinet.parent is None
        assert kitchen.children == []

    def test_cannot_go_inside_itself(self, inventory_client, kitchen, cabinet):
        response = inventory_client.post(f'/buckets/{kitchen.id}', data=rect(parent_id=cabinet.id))
        assert response.status_code == 400
        assert kitchen.parent is None

    def test_missing_bucket(self, inventory_client, db):
        assert inventory_client.post('/buckets/9', data=rect()).status_code == 404


class TestDeleteBucket:
    def test_whats_inside_moves_up(self, inventory_client, db, kitchen, cabinet):
        shelf = Bucket(label='Shelf', x=4, y=5, width=2, height=2, parent=cabinet)
        db.session.add_all([shelf, Listing(title='Toaster', bucket=cabinet)])
        db.session.commit()
        response = inventory_client.post(f'/buckets/{cabinet.id}/delete')
        assert response.status_code == 200
        assert [b.label for b in Bucket.query.order_by(Bucket.id)] == ['Kitchen', 'Shelf']
        assert shelf.parent == kitchen
        assert Listing.query.one().bucket == kitchen

    def test_top_level_items_leave_every_room(self, inventory_client, db, kitchen):
        db.session.add(Listing(title='Toaster', bucket=kitchen))
        db.session.commit()
        inventory_client.post(f'/buckets/{kitchen.id}/delete')
        assert Listing.query.one().bucket_id is None

    def test_missing_bucket(self, inventory_client, db):
        assert inventory_client.post('/buckets/9/delete').status_code == 404


class TestMoveListing:
    def test_put_in_and_take_out(self, inventory_client, db, kitchen):
        db.session.add(Listing(title='Toaster'))
        db.session.commit()
        response = inventory_client.post('/listings/1/bucket', data={'bucket_id': kitchen.id})
        assert response.json['items'][0]['bucket_id'] == kitchen.id
        inventory_client.post('/listings/1/bucket', data={'bucket_id': ''})
        assert Listing.query.one().bucket_id is None

    @pytest.mark.parametrize('bucket_id', ['9', 'abc'])
    def test_unknown_bucket(self, inventory_client, db, bucket_id):
        db.session.add(Listing(title='Toaster'))
        db.session.commit()
        assert inventory_client.post('/listings/1/bucket', data={'bucket_id': bucket_id}).status_code == 404

    def test_missing_listing(self, inventory_client, db):
        assert inventory_client.post('/listings/9/bucket', data={'bucket_id': ''}).status_code == 404


class TestListingForm:
    def form(self, **overrides):
        return {'title': 'Toaster', 'condition': 'Good', 'status': 'draft', **overrides}

    def test_create_in_bucket(self, inventory_client, cabinet):
        page = inventory_client.get(f'/listings/new?bucket_id={cabinet.id}').data.decode()
        assert f'<option selected value="{cabinet.id}">Kitchen &gt; Cabinet</option>' in page
        inventory_client.post('/listings/new', data=self.form(bucket_id=str(cabinet.id)))
        listing = Listing.query.one()
        assert listing.bucket == cabinet
        assert b'Kitchen &gt; Cabinet' in inventory_client.get(f'/listings/{listing.id}').data

    def test_edit_keeps_and_clears_bucket(self, inventory_client, db, kitchen):
        db.session.add(Listing(title='Toaster', condition='Good', bucket=kitchen))
        db.session.commit()
        page = inventory_client.get('/listings/1/edit').data.decode()
        assert f'<option selected value="{kitchen.id}">Kitchen</option>' in page
        inventory_client.post('/listings/1/edit', data=self.form(bucket_id=''))
        assert Listing.query.one().bucket_id is None

    def test_unknown_bucket_rejected(self, inventory_client, db):
        response = inventory_client.post('/listings/new', data=self.form(bucket_id='9'))
        assert b'Not a valid choice' in response.data
        assert Listing.query.count() == 0
