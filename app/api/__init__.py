from flask_smorest import Api, Blueprint

api = Api()
api_bp = Blueprint(
    "api",
    __name__,
    url_prefix="/api",
    description=(
        "Session-authenticated course enrollment, lesson progress and reviews. "
        "Mutating requests require an X-CSRFToken header."
    ),
)

from . import routes
