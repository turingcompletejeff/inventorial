"""Tests for the Bucket model."""
from app.models import Bucket, Listing


def bucket(db, label, x=0, y=0, width=10, height=10, parent=None):
    b = Bucket(label=label, x=x, y=y, width=width, height=height, parent=parent)
    db.session.add(b)
    db.session.commit()
    return b


def test_path_and_descendants(db):
    kitchen = bucket(db, 'Kitchen')
    cabinet = bucket(db, 'Cabinet', parent=kitchen)
    shelf = bucket(db, 'Top shelf', parent=cabinet)
    assert shelf.path == 'Kitchen > Cabinet > Top shelf'
    assert kitchen.descendants() == [cabinet, shelf]
    assert shelf.ancestors() == [cabinet, kitchen]
    assert Bucket.choices() == [(kitchen.id, 'Kitchen'), (cabinet.id, 'Kitchen > Cabinet'),
                                (shelf.id, 'Kitchen > Cabinet > Top shelf')]


def test_cannot_go_inside_itself(db):
    kitchen = bucket(db, 'Kitchen')
    cabinet = bucket(db, 'Cabinet', parent=kitchen)
    assert kitchen.can_be_inside(None)
    assert not kitchen.can_be_inside(kitchen)
    assert not kitchen.can_be_inside(cabinet)
    assert cabinet.can_be_inside(kitchen)


def test_move_brings_descendants(db):
    kitchen = bucket(db, 'Kitchen', x=2, y=2, width=20, height=20)
    cabinet = bucket(db, 'Cabinet', x=4, y=5, width=5, height=5, parent=kitchen)
    kitchen.move_to(10, 1)
    assert (kitchen.x, kitchen.y) == (10, 1)
    assert (cabinet.x, cabinet.y) == (12, 4)


def test_listing_belongs_to_bucket(db):
    kitchen = bucket(db, 'Kitchen')
    db.session.add(Listing(title='Toaster', bucket=kitchen))
    db.session.commit()
    assert [item.title for item in kitchen.listings] == ['Toaster']
    assert Bucket.query.one().to_dict() == {'id': kitchen.id, 'label': 'Kitchen', 'color': '#ffffff', 'x': 0, 'y': 0,
                                            'width': 10, 'height': 10, 'parent_id': None}
