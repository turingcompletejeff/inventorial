from app import db
from datetime import datetime, timezone

LISTING_STATUSES = ['draft', 'researching', 'on hold', 'ready', 'listed', 'sold', 'archived']
LISTING_CONDITIONS = ['New', 'Like New', 'Excellent', 'Good', 'Fair', 'For Parts']
LISTING_SITES = {'ebay': 'eBay', 'craigslist': 'Craigslist', 'facebook': 'FB Marketplace'}


def utcnow():
    return datetime.now(timezone.utc)


class Listing(db.Model):
    """An item being researched, listed for sale or sold."""
    __tablename__ = 'listings'
    id = db.Column(db.Integer, primary_key=True)
    jira_issue_key = db.Column(db.String(50), nullable=True, index=True)
    title = db.Column(db.String(255), nullable=False)
    description = db.Column(db.Text, nullable=True)
    category = db.Column(db.String(100), nullable=True)
    condition = db.Column(db.String(50), nullable=True)
    measurements = db.Column(db.Text, nullable=True)
    status = db.Column(db.String(50), nullable=False, default='draft', server_default='draft', index=True)

    cost = db.Column(db.Numeric(10, 2), nullable=True)
    quantity_on_hand = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    quantity_on_order = db.Column(db.Integer, nullable=False, default=0, server_default='0')
    min_quantity = db.Column(db.Integer, nullable=True)
    max_quantity = db.Column(db.Integer, nullable=True)
    # Where the item is listed: [{'site': a LISTING_SITES key, 'url': ...}]. Entries may carry extra keys.
    listings = db.Column(db.JSON, nullable=False, default=list, server_default='[]')
    # Where the item is kept, a room or a space in one, see Bucket
    bucket_id = db.Column(db.Integer, db.ForeignKey('buckets.id', ondelete='SET NULL'), nullable=True, index=True)
    # Its picture in the rooms inventory: a file in static/img/inventory-UI/items, such as 'food/001_carrot.png'
    icon = db.Column(db.String(200), nullable=True)

    # Calculated from sources, see recalculate_prices()
    price_min = db.Column(db.Numeric(10, 2), nullable=True)
    price_max = db.Column(db.Numeric(10, 2), nullable=True)
    suggested_price = db.Column(db.Numeric(10, 2), nullable=True)
    # Entered by the user
    list_price = db.Column(db.Numeric(10, 2), nullable=True)
    sold_price = db.Column(db.Numeric(10, 2), nullable=True)

    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    listed_at = db.Column(db.DateTime, nullable=True)
    sold_at = db.Column(db.DateTime, nullable=True)

    images = db.relationship('ListingImage', back_populates='listing', cascade='all, delete-orphan',
                             order_by='ListingImage.id')
    sources = db.relationship('ListingSource', back_populates='listing', cascade='all, delete-orphan',
                              order_by='(ListingSource.price.is_(None), ListingSource.price)')
    bucket = db.relationship('Bucket', back_populates='listings')

    @staticmethod
    def below_min():
        """Query for items to restock: fewer on hand than their min. Never archived items, or ones without a min"""
        return Listing.query.filter(Listing.min_quantity.isnot(None), Listing.quantity_on_hand < Listing.min_quantity,
                                    Listing.status != 'archived')

    def set_status(self, status):
        """Change status, stamping listed_at / sold_at. Returns True if it changed."""
        if status not in LISTING_STATUSES:
            raise ValueError(f'Unknown listing status: {status}')
        if status == self.status:
            return False

        self.status = status
        if status == 'listed':
            self.listed_at = utcnow()
        elif status == 'sold':
            self.sold_at = utcnow()
        return True

    def set_listings(self, links):
        """Replace the site links, keeping any extra info already stored for a link that stays."""
        known = {(entry['site'], entry['url']): entry for entry in self.listings or []}
        self.listings = [{**known.get((link['site'], link['url']), {}), 'site': link['site'], 'url': link['url']}
                         for link in links]

    def recalculate_prices(self):
        """Derive the price range and suggested price (the average) from the sources."""
        prices = [s.price for s in self.sources if s.price is not None]
        self.price_min = min(prices) if prices else None
        self.price_max = max(prices) if prices else None
        self.suggested_price = round(sum(prices) / len(prices), 2) if prices else None

    def __repr__(self):
        return f'<Listing {self.id} {self.title}>'


class ListingImage(db.Model):
    __tablename__ = 'listing_images'
    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey('listings.id', ondelete='CASCADE'), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False, unique=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    listing = db.relationship('Listing', back_populates='images')


class ListingSource(db.Model):
    """A comparable item found elsewhere, used to work out a price."""
    __tablename__ = 'listing_sources'
    __table_args__ = (db.UniqueConstraint('listing_id', 'url', name='uq_listing_sources_listing_url'),)
    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column(db.Integer, db.ForeignKey('listings.id', ondelete='CASCADE'), nullable=False, index=True)
    title = db.Column(db.Text, nullable=False)
    url = db.Column(db.Text, nullable=False)
    price = db.Column(db.Numeric(10, 2), nullable=True)
    location = db.Column(db.Text, nullable=True)
    posted_date = db.Column(db.Text, nullable=True)
    description = db.Column(db.Text, nullable=True)
    condition = db.Column(db.Text, nullable=True)
    measurements = db.Column(db.Text, nullable=True)
    image_url = db.Column(db.Text, nullable=True)
    scraped_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    listing = db.relationship('Listing', back_populates='sources')
