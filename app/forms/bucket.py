from flask_wtf import FlaskForm
from wtforms import StringField, IntegerField
from wtforms.validators import AnyOf, DataRequired, Length, NumberRange, Optional, Regexp, ValidationError
from app.forms.listing import strip
from app.utils.icons import icon_choices, CONTAINER_ICONS
from app.models.bucket import BUCKET_STYLES, DEFAULT_BUCKET_STYLE, MAX_GRID_COLUMNS, MAX_GRID_ROWS


class BucketForm(FlaskForm):
    """One rectangle of the rooms layout that rooms.js saves. Sizes are in grid cells.
    parent_id can be negative: a bucket that is new in the same layout."""
    label = StringField('Label', filters=[strip], validators=[DataRequired(), Length(max=100)])
    color = StringField('Color', filters=[lambda v: v.lower() if v else v], validators=[
        DataRequired(), Regexp(r'^#[0-9a-f]{6}$', message='Pick a color such as #a5d6a7.')])
    style = StringField('Style', filters=[lambda v: v or DEFAULT_BUCKET_STYLE], validators=[
        AnyOf(BUCKET_STYLES, message='Pick stone, iron or wood.')])
    icon = StringField('Icon', filters=[strip])  # checked by validate_icon; Optional() would skip it without formdata
    x = IntegerField('X', validators=[NumberRange(min=0, max=MAX_GRID_COLUMNS - 1)])
    y = IntegerField('Y', validators=[NumberRange(min=0, max=MAX_GRID_ROWS - 1)])
    width = IntegerField('Width', validators=[NumberRange(min=1, max=MAX_GRID_COLUMNS)])
    height = IntegerField('Height', validators=[NumberRange(min=1, max=MAX_GRID_ROWS)])
    parent_id = IntegerField('Inside', validators=[Optional()])

    def validate_icon(self, field):
        if field.data and field.data not in icon_choices(CONTAINER_ICONS):
            raise ValidationError('Pick an icon from the containers folder.')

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
