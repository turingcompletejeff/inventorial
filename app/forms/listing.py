from flask_wtf import FlaskForm
from flask_wtf.file import MultipleFileField
from wtforms import (Form, FieldList, FormField, StringField, TextAreaField, SelectField, DecimalField, IntegerField,
                     URLField, SubmitField)
from wtforms.validators import DataRequired, Length, NumberRange, Optional, Regexp, URL, ValidationError
from app.models.listing import LISTING_STATUSES, LISTING_CONDITIONS, LISTING_SITES
from app.utils.icons import icon_choices, icon_label, ITEM_ICONS

JIRA_KEY_PATTERN = r'^[A-Za-z][A-Za-z0-9_]*-[0-9]+$'
MAX_PRICE = 99999999
MAX_QUANTITY = 2147483647
MAX_LINKS = 20

def strip(value):
    return (value.strip() or None) if value else None

def price_field(label):
    return DecimalField(label, places=2, validators=[Optional(), NumberRange(min=0, max=MAX_PRICE)])

def quantity_field(label, **kwargs):
    return IntegerField(label, validators=[Optional(), NumberRange(min=0, max=MAX_QUANTITY)], **kwargs)

def url_field(label):
    return URLField(label, filters=[strip], validators=[
        DataRequired(), URL(), Regexp(r'^https?://', message='Link must start with http:// or https://')])


class ListingLinkForm(Form):
    """One site an item is listed on. Nested in ListingForm, which has the CSRF token."""
    site = SelectField('Site', choices=[('', 'select site...')] + list(LISTING_SITES.items()), validators=[DataRequired()])
    url = url_field('Link')


class ListingForm(FlaskForm):
    title = StringField('Title', filters=[strip], validators=[DataRequired(), Length(max=255)])
    jira_issue_key = StringField('JIRA ticket', filters=[strip], validators=[
        Optional(), Length(max=50), Regexp(JIRA_KEY_PATTERN, message='Use a ticket key such as ABC-123.')])
    status = SelectField('Status', choices=LISTING_STATUSES, default='draft')
    condition = SelectField('Condition', choices=[('', 'select condition...')] + [(c, c) for c in LISTING_CONDITIONS],
                            validators=[DataRequired()])
    category = StringField('Category', filters=[strip], validators=[Optional(), Length(max=100)])
    measurements = StringField('Measurements', filters=[strip])
    description = TextAreaField('Description', filters=[strip])
    cost = price_field('Cost')
    quantity_on_hand = quantity_field('Quantity on hand', default=0)
    quantity_on_order = quantity_field('Quantity on order', default=0)
    min_quantity = quantity_field('Min')
    max_quantity = quantity_field('Max')
    listings = FieldList(FormField(ListingLinkForm), max_entries=MAX_LINKS)
    # Choices come from the buckets table, see set_bucket_choices()
    bucket_id = SelectField('Room', choices=[('', 'not in a room')], default='')
    # Choices are the files in static/img/inventory-UI/items, see set_icon_choices()
    icon = SelectField('Icon', choices=[('', 'none')], default='')
    list_price = price_field('List price')
    sold_price = price_field('Sold price')
    images = MultipleFileField('Add photos')
    submit = SubmitField('Save')

    @property
    def blank_listing(self):
        """An empty site row, which listings.js copies when a site is added."""
        return ListingLinkForm(prefix='listings-__index__-')

    def set_bucket_choices(self, choices):
        """choices: (id, path) pairs, as Bucket.choices() gives them."""
        self.bucket_id.choices = [('', 'not in a room')] + [(str(id), path) for id, path in choices]

    def set_icon_choices(self):
        self.icon.choices = [('', 'none')] + [(icon, icon_label(icon)) for icon in icon_choices(ITEM_ICONS)]

    def validate_max_quantity(self, field):
        if field.data is not None and self.min_quantity.data is not None and field.data < self.min_quantity.data:
            raise ValidationError('Max cannot be less than min.')


class ListingSourceForm(FlaskForm):
    url = url_field('Link')
    title = StringField('Title', filters=[strip], validators=[DataRequired()])
    price = price_field('Price')
    location = StringField('Location', filters=[strip])
    condition = StringField('Condition', filters=[strip])
    submit = SubmitField('Add comparable')
