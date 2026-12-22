import math
from flask_wtf import FlaskForm
from wtforms import StringField, IntegerField, FloatField, BooleanField
from wtforms.validators import AnyOf, DataRequired, Length, NumberRange, Optional, Regexp, ValidationError
from app.forms.listing import strip
from app.utils.icons import icon_choices, CONTAINER_ICONS
from app.utils.decor import decor_choices, WALL_COUNT, FLOOR_COUNT, DEFAULT_WALL, DEFAULT_FLOOR
from app.models.bucket import BUCKET_KINDS, BUCKET_STYLES, DEFAULT_BUCKET_STYLE, MAX_GRID_COLUMNS, MAX_GRID_ROWS


class NumberField(FloatField):
    """A float from data as well as formdata: FloatField leaves data as it's given, an int or a string"""
    def process_data(self, value):
        try:
            self.data = None if value is None or isinstance(value, bool) else float(value)
        except (ValueError, TypeError):
            self.data = None
            raise ValueError(self.gettext('Not a valid float value.'))


def default(value):
    return lambda v: value if v is None else v


class BucketForm(FlaskForm):
    """One room, piece of furniture or container of the rooms layout that rooms.js saves.
    Sizes are in grid cells. parent_id can be negative: a bucket that is new in the same layout."""
    label = StringField('Label', filters=[strip], validators=[DataRequired(), Length(max=100)])
    kind = StringField('Kind', filters=[lambda v: v or 'room'], validators=[
        AnyOf(BUCKET_KINDS, message='Pick room, furniture or container.')])
    color = StringField('Color', filters=[lambda v: v.lower() if v else v], validators=[
        DataRequired(), Regexp(r'^#[0-9a-f]{6}$', message='Pick a color such as #a5d6a7.')])
    style = StringField('Style', filters=[lambda v: v or DEFAULT_BUCKET_STYLE], validators=[
        AnyOf(BUCKET_STYLES, message='Pick stone, iron or wood.')])
    # icon and sprite are checked by validate_icon and validate_sprite; Optional() would skip those without formdata
    icon = StringField('Icon', filters=[strip])
    sprite = StringField('Picture', filters=[strip])
    storage = BooleanField('Holds things')
    flipped = BooleanField('Flipped')
    wall = IntegerField('Wall', filters=[default(DEFAULT_WALL)], validators=[NumberRange(min=0, max=WALL_COUNT - 1)])
    floor = IntegerField('Floor', filters=[default(DEFAULT_FLOOR)], validators=[NumberRange(min=0, max=FLOOR_COUNT - 1)])
    # Furniture can stand between the grid's dots; everything else is on whole cells
    x = NumberField('X', validators=[NumberRange(min=0, max=MAX_GRID_COLUMNS - 1)])
    y = NumberField('Y', validators=[NumberRange(min=0, max=MAX_GRID_ROWS - 1)])
    width = IntegerField('Width', validators=[NumberRange(min=1, max=MAX_GRID_COLUMNS)])
    height = IntegerField('Height', validators=[NumberRange(min=1, max=MAX_GRID_ROWS)])
    parent_id = IntegerField('Inside', validators=[Optional()])

    def validate_icon(self, field):
        if field.data and field.data not in icon_choices(CONTAINER_ICONS):
            raise ValidationError('Pick an icon from the containers folder.')

    def validate_sprite(self, field):
        if self.kind.data == 'furniture' and field.data not in decor_choices():
            raise ValidationError('Pick a piece of furniture from the household_decor folder.')

    def validate_x(self, field):
        if field.data is not None and not (math.isfinite(field.data) and (self.kind.data == 'furniture' or field.data.is_integer())):
            raise ValidationError('Rooms go on whole grid cells.')

    validate_y = validate_x

    def validate_width(self, field):
        if self.x.data is not None and field.data is not None and self.x.data + field.data > MAX_GRID_COLUMNS:
            raise ValidationError('The rectangle runs off the right edge of the grid.')

    def validate_height(self, field):
        if self.y.data is not None and field.data is not None and self.y.data + field.data > MAX_GRID_ROWS:
            raise ValidationError('The rectangle runs off the bottom of the grid.')

    def first_error(self):
        for field in self:
            if field.errors:
                return f'{field.label.text}: {field.errors[0]}'
        return 'Please check the rectangle and try again.'
