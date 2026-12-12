from flask_wtf import FlaskForm
from wtforms import BooleanField, IntegerField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, InputRequired, Length, NumberRange


def _strip(value):
    return value.strip() if isinstance(value, str) else value


class CourseForm(FlaskForm):
    title = StringField(
        "Назва курсу",
        filters=[_strip],
        validators=[
            DataRequired(message="Вкажіть назву курсу."),
            Length(min=3, max=160, message="Назва має містити від 3 до 160 символів."),
        ],
    )
    description = TextAreaField(
        "Опис",
        filters=[_strip],
        validators=[
            DataRequired(message="Вкажіть опис курсу."),
            Length(max=20000, message="Опис не може бути довшим за 20 000 символів."),
        ],
    )
    category_name = StringField(
        "Категорія",
        filters=[_strip],
        validators=[Length(max=128, message="Назва категорії задовга.")],
    )
    is_published = BooleanField("Опублікувати курс")
    submit = SubmitField("Зберегти курс")


class LessonForm(FlaskForm):
    title = StringField(
        "Назва уроку",
        filters=[_strip],
        validators=[
            DataRequired(message="Вкажіть назву уроку."),
            Length(min=2, max=160, message="Назва має містити від 2 до 160 символів."),
        ],
    )
    content = TextAreaField(
        "Вміст",
        filters=[_strip],
        validators=[
            DataRequired(message="Вкажіть вміст уроку."),
            Length(max=50000, message="Вміст не може бути довшим за 50 000 символів."),
        ],
    )
    position = IntegerField(
        "Порядок",
        validators=[
            InputRequired(message="Вкажіть порядковий номер."),
            NumberRange(min=1, message="Порядок має бути додатним числом."),
        ],
        default=1,
    )
    submit = SubmitField("Зберегти урок")


class DeleteForm(FlaskForm):
    submit = SubmitField("Видалити")
