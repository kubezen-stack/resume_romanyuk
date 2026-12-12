import warnings

from flask import current_app
from flask_ckeditor import CKEditorField
from flask_wtf import FlaskForm
from flask_wtf.file import FileField
from PIL import Image, UnidentifiedImageError
from werkzeug.datastructures import FileStorage
from wtforms import (
    BooleanField,
    IntegerField,
    SelectField,
    StringField,
    SubmitField,
)
from wtforms.validators import (
    DataRequired,
    InputRequired,
    Length,
    NumberRange,
    ValidationError,
)


def _strip(value):
    return value.strip() if isinstance(value, str) else value


ALLOWED_IMAGE_FORMATS = {
    "PNG": ".png",
    "JPEG": ".jpg",
}


def validate_course_image(form, field):
    image = field.data
    if not isinstance(image, FileStorage) or not image.filename:
        return

    stream = image.stream
    stream.seek(0, 2)
    size = stream.tell()
    stream.seek(0)
    limit = current_app.config["MAX_COURSE_IMAGE_SIZE"]
    if size > limit:
        raise ValidationError(
            f"Зображення має бути не більше {limit // (1024 * 1024)} МБ."
        )

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(stream) as decoded:
                image_format = decoded.format
                decoded.verify()
    except (
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ):
        raise ValidationError("Завантажте коректне зображення PNG або JPEG.")
    finally:
        stream.seek(0)

    expected_extension = ALLOWED_IMAGE_FORMATS.get(image_format)
    actual_extension = "." + image.filename.rsplit(".", 1)[-1].lower()
    if expected_extension is None or actual_extension not in {
        expected_extension,
        ".jpeg" if image_format == "JPEG" else expected_extension,
    }:
        raise ValidationError("Дозволені лише коректні зображення PNG або JPEG.")


class CourseForm(FlaskForm):
    title = StringField(
        "Назва курсу",
        filters=[_strip],
        validators=[
            DataRequired(message="Вкажіть назву курсу."),
            Length(min=3, max=160, message="Назва має містити від 3 до 160 символів."),
        ],
    )
    description = CKEditorField(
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
    image = FileField("Зображення курсу", validators=[validate_course_image])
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
    content = CKEditorField(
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


class ReviewForm(FlaskForm):
    rating = SelectField(
        "Оцінка",
        coerce=int,
        choices=[(rating, f"{rating} / 5") for rating in range(1, 6)],
        validators=[InputRequired(message="Оберіть оцінку.")],
    )
    text = CKEditorField(
        "Відгук",
        filters=[_strip],
        validators=[
            DataRequired(message="Напишіть відгук."),
            Length(max=5000, message="Відгук не може бути довшим за 5 000 символів."),
        ],
    )
    submit = SubmitField("Надіслати відгук")
