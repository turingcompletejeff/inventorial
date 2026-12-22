import sqlalchemy as sa
from app import db
from app.models.listing import utcnow

DEFAULT_BUCKET_COLOR = '#ffffff'
# How a bucket is drawn: the panel and slot art in static/img/inventory-UI
BUCKET_STYLES = ('stone', 'iron', 'wood')
DEFAULT_BUCKET_STYLE = 'stone'
# A room is drawn on the grid with walls and a floor. Furniture stands in a room, and some of it holds
# things. A container (a bag, a box) is inside furniture or another container, and has no place on the grid.
BUCKET_KINDS = ('room', 'furniture', 'container')
# The rooms grid, in cells. Rectangles are stored in cells, not pixels.
# Each user picks their grid size (User.rooms_columns and rooms_rows), up to the max.
DEFAULT_GRID_COLUMNS = 40
DEFAULT_GRID_ROWS = 25
MAX_GRID_COLUMNS = 200
MAX_GRID_ROWS = 200


def whole(number):
    """2.0 -> 2, so whole cells stay whole numbers in the page"""
    return int(number) if number is not None and float(number).is_integer() else number


class Bucket(db.Model):
    """Somewhere items are kept: a room, a piece of furniture in it, or a container in that.

    A bucket inside another (a bag in a dresser in the bedroom) points to it with parent_id. Rooms and
    furniture are rectangles in absolute grid cells, so rooms.js moves a room's furniture along with it.
    """
    __tablename__ = 'buckets'
    id = db.Column(db.Integer, primary_key=True)
    label = db.Column(db.String(100), nullable=False)
    kind = db.Column(db.String(20), nullable=False, default='room', server_default='room')
    color = db.Column(db.String(7), nullable=False, default=DEFAULT_BUCKET_COLOR, server_default=DEFAULT_BUCKET_COLOR)
    style = db.Column(db.String(20), nullable=False, default=DEFAULT_BUCKET_STYLE, server_default=DEFAULT_BUCKET_STYLE)
    # A bucket inside another shows as a container: this file in static/img/inventory-UI/containers
    icon = db.Column(db.String(200), nullable=True)
    # Furniture: its picture in static/img/inventory-UI/household_decor, and whether it holds things
    # (a dresser) or is only for looks (a plant)
    sprite = db.Column(db.String(200), nullable=True)
    storage = db.Column(db.Boolean, nullable=False, default=False, server_default=sa.false())
    # Furniture: drawn mirrored, so a chair can face the other way
    flipped = db.Column(db.Boolean, nullable=False, default=False, server_default=sa.false())
    # Rooms: the wall and floor, by their place in household_decor/walls_and_floors.png
    wall = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    floor = db.Column(db.Integer, nullable=False, default=1, server_default='1')
    # Rooms sit on whole cells. Furniture can stand anywhere, so x and y can have fractions of a cell.
    x = db.Column(db.Float, nullable=False)
    y = db.Column(db.Float, nullable=False)
    width = db.Column(db.Integer, nullable=False)
    height = db.Column(db.Integer, nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey('buckets.id', ondelete='SET NULL'), nullable=True, index=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    parent = db.relationship('Bucket', remote_side=[id], back_populates='children')
    children = db.relationship('Bucket', back_populates='parent', order_by='Bucket.id')
    listings = db.relationship('Listing', back_populates='bucket', order_by='Listing.title')

    def ancestors(self):
        """Parent first, then its parent, up to the top."""
        found = []
        bucket = self.parent
        while bucket is not None and bucket not in found:
            found.append(bucket)
            bucket = bucket.parent
        return found

    def descendants(self):
        found = []
        for child in self.children:
            found.append(child)
            found.extend(child.descendants())
        return found

    @property
    def path(self):
        """'Kitchen > Cabinet > Top shelf'"""
        return ' > '.join(b.label for b in reversed([self] + self.ancestors()))

    def to_dict(self):
        return {'id': self.id, 'label': self.label, 'kind': self.kind, 'color': self.color, 'style': self.style,
                'icon': self.icon, 'sprite': self.sprite, 'storage': self.storage,
                'flipped': self.flipped, 'wall': self.wall, 'floor': self.floor,
                'x': whole(self.x), 'y': whole(self.y), 'width': self.width, 'height': self.height, 'parent_id': self.parent_id}

    @property
    def holds_things(self):
        """Items can go in rooms, containers and furniture that holds things, but not decorations"""
        return self.kind != 'furniture' or self.storage

    @staticmethod
    def choices():
        """(id, path) for every bucket that holds things, sorted by path, for select boxes."""
        return sorted(((b.id, b.path) for b in Bucket.query.all() if b.holds_things), key=lambda choice: choice[1].lower())

    def __repr__(self):
        return f'<Bucket {self.id} {self.label}>'
