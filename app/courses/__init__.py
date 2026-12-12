from flask import Blueprint

courses_bp = Blueprint(
    "courses",
    __name__,
    template_folder="templates",
    url_prefix="/courses",
)

from . import models, views
