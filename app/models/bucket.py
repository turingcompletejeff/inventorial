from app import db
from app.models.listing import utcnow

DEFAULT_BUCKET_COLOR = '#ffffff'
# The rooms grid, in cells. Rectangles are stored in cells, not pixels.
GRID_COLUMNS = 80
GRID_ROWS = 50


class Bucket(db.Model):
    """A room, container or space that items are kept in, drawn as a rectangle on the rooms grid.

    A bucket inside another (a shelf in a cabinet in the kitchen) points to it with parent_id.
    Positions are absolute grid cells, so moving a parent means moving its descendants too.
    """
    __tablename__ = 'buckets'
    id = db.Column(db.Integer, primary_key=True)
    label = db.Column(db.String(100), nullable=False)
    color = db.Column(db.String(7), nullable=False, default=DEFAULT_BUCKET_COLOR, server_default=DEFAULT_BUCKET_COLOR)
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

    def can_be_inside(self, parent):
        """A bucket can't be inside itself or anything inside it."""
        return parent is None or (parent is not self and parent not in self.descendants())

    def move_to(self, x, y):
        """Move to a new top left corner, bringing everything inside along."""
        dx, dy = x - self.x, y - self.y
        for bucket in [self] + self.descendants():
            bucket.x = max(0, bucket.x + dx)
            bucket.y = max(0, bucket.y + dy)

    def to_dict(self):
        return {'id': self.id, 'label': self.label, 'color': self.color, 'x': self.x, 'y': self.y,
                'width': self.width, 'height': self.height, 'parent_id': self.parent_id}

    @staticmethod
    def choices():
        """(id, path) for every bucket, sorted by path, for select boxes."""
        return sorted(((b.id, b.path) for b in Bucket.query.all()), key=lambda choice: choice[1].lower())

    def __repr__(self):
        return f'<Bucket {self.id} {self.label}>'
