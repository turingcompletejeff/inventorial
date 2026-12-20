from app import db
from app.models.listing import utcnow

DEFAULT_BUCKET_COLOR = '#ffffff'
# How a bucket is drawn: the panel and slot art in static/img/inventory-UI
BUCKET_STYLES = ('stone', 'iron', 'wood')
DEFAULT_BUCKET_STYLE = 'stone'
# The rooms grid, in cells. Rectangles are stored in cells, not pixels.
# Each user picks their grid size (User.rooms_columns and rooms_rows), up to the max.
DEFAULT_GRID_COLUMNS = 40
DEFAULT_GRID_ROWS = 25
MAX_GRID_COLUMNS = 200
MAX_GRID_ROWS = 200


class Bucket(db.Model):
    """A room, container or space that items are kept in, drawn as a rectangle on the rooms grid.

    A bucket inside another (a shelf in a cabinet in the kitchen) points to it with parent_id.
    Positions are absolute grid cells, so rooms.js moves a parent's descendants along with it.
    """
    __tablename__ = 'buckets'
    id = db.Column(db.Integer, primary_key=True)
    label = db.Column(db.String(100), nullable=False)
    color = db.Column(db.String(7), nullable=False, default=DEFAULT_BUCKET_COLOR, server_default=DEFAULT_BUCKET_COLOR)
    style = db.Column(db.String(20), nullable=False, default=DEFAULT_BUCKET_STYLE, server_default=DEFAULT_BUCKET_STYLE)
    # A bucket inside another shows as a container: this file in static/img/inventory-UI/containers
    icon = db.Column(db.String(200), nullable=True)
    x = db.Column(db.Integer, nullable=False)
    y = db.Column(db.Integer, nullable=False)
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
        return {'id': self.id, 'label': self.label, 'color': self.color, 'style': self.style, 'icon': self.icon, 'x': self.x, 'y': self.y,
                'width': self.width, 'height': self.height, 'parent_id': self.parent_id}

    @staticmethod
    def choices():
        """(id, path) for every bucket, sorted by path, for select boxes."""
        return sorted(((b.id, b.path) for b in Bucket.query.all()), key=lambda choice: choice[1].lower())

    def __repr__(self):
        return f'<Bucket {self.id} {self.label}>'
