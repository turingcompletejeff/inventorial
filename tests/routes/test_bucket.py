"""Tests for the rooms dashboard and bucket routes."""
import json

import pytest

from app.models import Bucket, Listing


def rect(**overrides):
    return {'label': 'Kitchen', 'color': '#A5D6A7', 'x': 2, 'y': 3, 'width': 10, 'height': 8, 'parent_id': None,
            **overrides}


@pytest.fixture
def kitchen(db):
    room = Bucket(label='Kitchen', color='#a5d6a7', x=2, y=3, width=20, height=15)
    db.session.add(room)
    db.session.commit()
    return room


CABINET = 'kitchen_dining/06_drawer_base_cabinet.png'
FRIDGE = 'kitchen_dining/01_refrigerator_top_freezer.png'
PLANT = 'electronics/18_potted_monstera.png'


@pytest.fixture
def cabinet(db, kitchen):
    piece = Bucket(label='Cabinet', kind='furniture', sprite=CABINET, storage=True, x=4, y=5, width=1, height=1,
                   parent=kitchen)
    db.session.add(piece)
    db.session.commit()
    return piece


def furniture(**overrides):
    return rect(**{'label': 'Fridge', 'kind': 'furniture', 'sprite': FRIDGE, 'storage': True, 'width': 2, 'height': 2,
                   'parent_id': -1, **overrides})


def container(**overrides):
    return rect(**{'label': 'Bag', 'kind': 'container', 'x': 0, 'y': 0, 'width': 1, 'height': 1, **overrides})


class TestAccess:
    PAGES = ['/rooms']
    ACTIONS = ['/rooms/layout', '/listings/1/bucket']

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
                                  'min': None, 'max': None, 'bucket_id': cabinet.id, 'icon': None, 'condition': None, 'cost': None,
                                  'price': None, 'photo': None}]
        assert f'data-selected="{cabinet.id}"' in page
        decor = json.loads(page.split('<script id="decor-data" type="application/json">')[1].split('</script>')[0])
        assert {'sprite': FRIDGE, 'label': 'refrigerator top freezer', 'group': 'kitchen dining', 'width': 2,
                'height': 2, 'storage': True} in decor
        assert {'sprite': PLANT, 'label': 'potted monstera', 'group': 'electronics', 'width': 1, 'height': 1,
                'storage': False} in decor
        assert all('walls_and_floors' not in piece['sprite'] for piece in decor)
        assert '<li class="selected"><a href="/rooms">home</a></li>' in page
        assert '>rooms</a>' not in page
        assert '<h1>Rooms</h1>' not in page

    def test_items_have_their_min_and_max(self, inventory_client, db):
        # rooms.js hides the quantity of a single item only when neither is set
        db.session.add(Listing(title='Eggs', quantity_on_hand=1, min_quantity=0, max_quantity=12))
        db.session.commit()
        page = inventory_client.get('/rooms').data.decode()
        data = json.loads(page.split('<script id="rooms-data" type="application/json">')[1].split('</script>')[0])
        assert [(i['quantity'], i['min'], i['max']) for i in data['items']] == [(1, 0, 12)]

    def test_items_to_restock(self, inventory_client, db, cabinet):
        db.session.add_all([Listing(title='Eggs', quantity_on_hand=1, min_quantity=6, bucket=cabinet),
                            Listing(title='Milk', quantity_on_hand=2, min_quantity=2),
                            Listing(title='Toaster')])
        db.session.commit()
        eggs = Listing.query.filter_by(title='Eggs').one()
        page = inventory_client.get('/rooms').data.decode()
        data = json.loads(page.split('<script id="rooms-data" type="application/json">')[1].split('</script>')[0])
        assert data['restock'] == [eggs.id]
        assert 'there are items to restock' in page
        assert 'sliced_ui/ui_068.png' in page
        # The page takes its data from these responses too
        moved = inventory_client.post(f'/listings/{eggs.id}/bucket', data={'bucket_id': ''})
        assert moved.json['restock'] == [eggs.id]
        saved = inventory_client.post('/rooms/layout', json=layout(cabinet.parent, cabinet))
        assert saved.json['restock'] == [eggs.id]

    def test_default_grid_grows_to_fit_the_rooms(self, inventory_client, db):
        assert b'data-columns="40" data-rows="25"' in inventory_client.get('/rooms').data
        db.session.add(Bucket(label='Garage', x=50, y=0, width=10, height=30))
        db.session.commit()
        assert b'data-columns="60" data-rows="30"' in inventory_client.get('/rooms').data

    def test_starts_editing_without_rooms(self, inventory_client, db):
        page = inventory_client.get('/rooms').data.decode()
        assert 'data-editing="true"' in page
        assert 'class="rooms-editing"' in page

    def test_starts_viewing_with_rooms(self, inventory_client, kitchen):
        page = inventory_client.get('/rooms').data.decode()
        assert 'data-editing="false"' in page
        assert 'class="rooms-viewing"' in page

    def test_edit_link_opens_editing(self, inventory_client, kitchen):
        assert b'data-editing="true"' in inventory_client.get('/rooms?edit=1').data

    def test_labels_cannot_break_out_of_the_data(self, inventory_client, db):
        db.session.add(Bucket(label='</script><b>x', x=0, y=0, width=1, height=1))
        db.session.commit()
        assert b'</script><b>x' not in inventory_client.get('/rooms').data


def layout(*buckets, columns=80, rows=50):
    return {'columns': columns, 'rows': rows, 'buckets': [{'id': b.id, **{k: v for k, v in b.to_dict().items() if k != 'id'}} if isinstance(b, Bucket) else b
                        for b in buckets]}


class TestSaveLayout:
    def save(self, client, *buckets, **grid):
        return client.post('/rooms/layout', json=layout(*buckets, **grid))

    def test_grid_size_saved_for_the_user(self, inventory_client, inventory_user):
        response = self.save(inventory_client, {'id': -1, **rect()}, columns=60, rows=30)
        assert (response.json['columns'], response.json['rows']) == (60, 30)
        assert (inventory_user.rooms_columns, inventory_user.rooms_rows) == (60, 30)
        page = inventory_client.get('/rooms').data.decode()
        assert 'data-columns="60" data-rows="30"' in page

    @pytest.mark.parametrize('grid', [{'columns': 0}, {'rows': 201}, {'columns': '40'}, {'rows': None}])
    def test_invalid_grid(self, inventory_client, db, grid):
        assert self.save(inventory_client, {'id': -1, **rect()}, **grid).status_code == 400
        assert Bucket.query.count() == 0

    def test_bucket_must_fit_on_the_grid(self, inventory_client, db):
        response = self.save(inventory_client, {'id': -1, **rect(x=15, width=10)}, columns=20)
        assert response.status_code == 400
        assert 'Make the grid bigger' in response.json['error']

    def test_create_nested(self, inventory_client, db):
        response = self.save(inventory_client, {'id': -1, **rect(wall=3, floor=20)},
                             {'id': -2, **furniture(width=9, height=9)},
                             {'id': -3, **container(parent_id=-2, x=5, y=5, width=3, height=3)},
                             {'id': -4, **container(label='Small bag', parent_id=-3)})
        assert response.status_code == 200
        kitchen, fridge, bag, small_bag = Bucket.query.order_by(Bucket.id).all()
        assert (kitchen.label, kitchen.color, kitchen.x, kitchen.parent, kitchen.wall, kitchen.floor) == (
            'Kitchen', '#a5d6a7', 2, None, 3, 20)
        assert (fridge.kind, fridge.sprite, fridge.storage, fridge.parent) == ('furniture', FRIDGE, True, kitchen)
        assert (fridge.width, fridge.height) == (2, 2)  # as big as its picture
        assert (bag.kind, bag.parent, bag.x, bag.y, bag.width, bag.height) == ('container', fridge, 0, 0, 1, 1)
        assert small_bag.parent == bag
        assert small_bag.path == 'Kitchen > Fridge > Bag > Small bag'
        assert response.json['buckets'] == [b.to_dict() for b in (kitchen, fridge, bag, small_bag)]

    def test_furniture_stands_between_the_dots(self, inventory_client, db):
        response = self.save(inventory_client, {'id': -1, **rect()}, {'id': -2, **furniture(x=3.40625, y=4.5)})
        assert response.status_code == 200
        fridge = Bucket.query.filter_by(label='Fridge').one()
        assert (fridge.x, fridge.y) == (3.40625, 4.5)
        assert response.json['buckets'][0]['x'] == 2  # whole cells stay whole numbers
        assert response.json['buckets'][1]['x'] == 3.40625
        assert 'data-columns="80" data-rows="50"' in inventory_client.get('/rooms').data.decode()

    def test_whole_numbers(self, inventory_client, db):
        """JSON sends whole numbers as ints, for rooms and for furniture on the dots"""
        response = self.save(inventory_client, {'id': -1, **rect(x=2, y=3)}, {'id': -2, **furniture(x=4, y=5)},
                             {'id': -3, **furniture(label='Desk', x=4.0, y=6.5)})
        assert response.status_code == 200
        assert [(b.x, b.y) for b in Bucket.query.order_by(Bucket.id)] == [(2, 3), (4, 5), (4, 6.5)]

    @pytest.mark.parametrize('bad', [{'x': 2.5}, {'y': 0.25}])
    def test_rooms_go_on_whole_cells(self, inventory_client, db, bad):
        response = self.save(inventory_client, {'id': -1, **rect(**bad)})
        assert response.status_code == 400
        assert 'whole grid cells' in response.json['error']

    def test_room_defaults(self, inventory_client, db):
        self.save(inventory_client, {'id': -1, **rect(kind=None, sprite=PLANT, storage=True)})
        room = Bucket.query.one()
        assert (room.kind, room.wall, room.floor, room.sprite, room.storage) == ('room', 0, 1, None, False)

    def test_flip_furniture(self, inventory_client, db):
        response = self.save(inventory_client, {'id': -1, **rect(flipped=True)}, {'id': -2, **furniture(flipped=True)},
                             {'id': -3, **furniture(label='Desk')})
        assert response.status_code == 200
        room, fridge, desk = Bucket.query.order_by(Bucket.id).all()
        assert (room.flipped, fridge.flipped, desk.flipped) == (False, True, False)  # only furniture flips
        assert [b['flipped'] for b in response.json['buckets']] == [False, True, False]
        fridge.flipped = False
        self.save(inventory_client, room, fridge, desk)
        assert not Bucket.query.filter_by(label='Fridge').one().flipped

    def test_decoration(self, inventory_client, db):
        self.save(inventory_client, {'id': -1, **rect()}, {'id': -2, **furniture(label='Plant', sprite=PLANT, storage=False)})
        plant = Bucket.query.filter_by(label='Plant').one()
        assert (plant.kind, plant.storage, plant.holds_things) == ('furniture', False, False)

    @pytest.mark.parametrize('entries', [
        [furniture(parent_id=None)],  # furniture outside a room
        [rect(), furniture(label='Desk'), furniture(parent_id=-2)],  # furniture on furniture
        [rect(), container(parent_id=-1)],  # a container right in a room
        [container(parent_id=None)],
        [rect(), furniture(), rect(label='Attic', parent_id=-2)],  # a room inside something
        [rect(), furniture(storage=False), container(parent_id=-2)],  # a bag in a plant
        [rect(), furniture(sprite='walls_and_floors.png')],
        [rect(), furniture(sprite='../panel-wood.png')],
        [rect(), furniture(sprite=None)],
    ])
    def test_invalid_places(self, inventory_client, db, entries):
        """Each entry's id is -1, -2, -3 in order"""
        response = self.save(inventory_client, *[{'id': -n, **entry} for n, entry in enumerate(entries, 1)])
        assert response.status_code == 400
        assert Bucket.query.count() == 0

    def test_style(self, inventory_client, db):
        self.save(inventory_client, {'id': -1, **rect(style='wood')}, {'id': -2, **rect(label='Shed', x=20)})
        assert [b.style for b in Bucket.query.order_by(Bucket.id)] == ['wood', 'stone']

    def test_container_icon(self, inventory_client, db):
        self.save(inventory_client, {'id': -1, **rect()}, {'id': -2, **furniture()},
                  {'id': -3, **container(parent_id=-2, icon='backpack.png')})
        assert Bucket.query.filter_by(label='Bag').one().icon == 'backpack.png'
        page = inventory_client.get('/rooms').data.decode()
        assert 'data-icon="chest_closed.png"' in page  # the containers folder is offered

    def test_update_and_move_to_another_room(self, inventory_client, db, kitchen, cabinet):
        moved = {**cabinet.to_dict(), 'label': 'Pantry', 'x': 40, 'y': 30, 'parent_id': -1}
        self.save(inventory_client, kitchen, {'id': -1, **rect(label='Garage', x=40, y=30)}, moved)
        assert (cabinet.label, cabinet.x, cabinet.y, cabinet.parent.label) == ('Pantry', 40, 30, 'Garage')

    def test_left_out_is_deleted_and_whats_inside_moves_up(self, inventory_client, db, kitchen, cabinet):
        bag = Bucket(label='Bag', kind='container', x=0, y=0, width=1, height=1, parent=cabinet)
        pouch = Bucket(label='Pouch', kind='container', x=0, y=0, width=1, height=1, parent=bag)
        db.session.add_all([bag, pouch, Listing(title='Toaster', bucket=cabinet), Listing(title='Cup', bucket=bag),
                            Listing(title='Coin', bucket=pouch)])
        db.session.commit()
        self.save(inventory_client, kitchen, cabinet)
        assert [b.label for b in Bucket.query.order_by(Bucket.id)] == ['Kitchen', 'Cabinet']
        assert {i.title: i.bucket for i in Listing.query} == {'Toaster': cabinet, 'Cup': cabinet, 'Coin': cabinet}

    def test_items_leave_furniture_that_stops_holding_things(self, inventory_client, db, kitchen, cabinet):
        db.session.add(Listing(title='Toaster', bucket=cabinet))
        db.session.commit()
        self.save(inventory_client, kitchen, {**cabinet.to_dict(), 'storage': False})
        assert Listing.query.one().bucket == kitchen

    def test_deleting_everything_takes_items_out(self, inventory_client, db, kitchen, cabinet):
        db.session.add(Listing(title='Toaster', bucket=cabinet))
        db.session.commit()
        assert self.save(inventory_client).json['buckets'] == []
        assert Listing.query.one().bucket_id is None

    @pytest.mark.parametrize('bad', [{'label': ' '}, {'color': 'red'}, {'color': '#12345'}, {'x': -1},
                                     {'width': 0}, {'height': 'tall'}, {'x': 75, 'width': 10},
                                     {'y': 45, 'height': 10}, {'parent_id': -9}, {'label': 'x' * 101},
                                     {'id': 'new'}, {'id': 99}, {'style': 'gold'},
                                     {'icon': 'food/001_carrot.png'}, {'icon': '../panel-wood.png'},
                                     {'kind': 'shed'}, {'x': float('nan')}, {'y': float('inf')},
                                     {'x': 'left'}, {'y': [1]}, {'x': True}, {'wall': 12}, {'floor': 28}, {'floor': -1}, {'wall': 'x'}])
    def test_invalid_changes_nothing(self, inventory_client, kitchen, bad):
        response = self.save(inventory_client, {'id': -1, **rect(**bad)})
        assert response.status_code == 400
        assert response.json['error']
        assert Bucket.query.all() == [kitchen]

    def test_cannot_go_inside_itself(self, inventory_client, kitchen, cabinet):
        response = self.save(inventory_client, {**kitchen.to_dict(), 'kind': 'container', 'parent_id': cabinet.id}, cabinet)
        assert response.status_code == 400
        assert kitchen.parent is None

    @pytest.mark.parametrize('body', [None, [], {}, {'buckets': 'x', 'columns': 40, 'rows': 25},
                                      {'buckets': ['x'], 'columns': 40, 'rows': 25}])
    def test_unreadable(self, inventory_client, db, body):
        assert inventory_client.post('/rooms/layout', json=body).status_code == 400


class TestMoveListing:
    def test_put_in_and_take_out(self, inventory_client, db, kitchen):
        db.session.add(Listing(title='Toaster'))
        db.session.commit()
        response = inventory_client.post('/listings/1/bucket', data={'bucket_id': kitchen.id})
        assert response.json['items'][0]['bucket_id'] == kitchen.id
        inventory_client.post('/listings/1/bucket', data={'bucket_id': ''})
        assert Listing.query.one().bucket_id is None

    def test_item_details_for_the_rooms_page(self, inventory_client, db, kitchen):
        db.session.add(Listing(title='Toaster', bucket=kitchen, icon='food/001_carrot.png', condition='Good',
                               cost=12, suggested_price=20.5, quantity_on_hand=2))
        db.session.commit()
        item = inventory_client.post('/listings/1/bucket', data={'bucket_id': kitchen.id}).json['items'][0]
        assert {k: item[k] for k in ('icon', 'condition', 'cost', 'price', 'quantity', 'photo')} == {
            'icon': 'food/001_carrot.png', 'condition': 'Good', 'cost': '12.00', 'price': '20.50', 'quantity': 2,
            'photo': None}

    def test_decorations_hold_nothing(self, inventory_client, db, kitchen):
        plant = Bucket(label='Plant', kind='furniture', sprite=PLANT, x=2, y=3, width=1, height=1, parent=kitchen)
        db.session.add_all([plant, Listing(title='Toaster')])
        db.session.commit()
        response = inventory_client.post('/listings/1/bucket', data={'bucket_id': plant.id})
        assert response.status_code == 400
        assert 'only for looks' in response.json['error']
        assert Listing.query.one().bucket_id is None
        assert Bucket.choices() == [(kitchen.id, 'Kitchen')]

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
