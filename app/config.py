import os
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))

load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    # Forms validate CSRF themselves so invalid submissions can render normally.
    WTF_CSRF_CHECK_DEFAULT = False

    CONTACT_LOG_FILE = os.path.join(BASE_DIR, "logs", "contacts.log")

    PRODUCTS_DB_FILE = os.path.join(BASE_DIR, "data", "products.json")
    PRODUCT_UPLOAD_FOLDER = os.path.join(BASE_DIR, "app", "products", "static", "uploads")
    COURSE_UPLOAD_FOLDER = os.path.join(BASE_DIR, "app", "courses", "static", "uploads")
    MAX_COURSE_IMAGE_SIZE = 2 * 1024 * 1024
    MAX_IMAGE_SIZE = 2 * 1024 * 1024
    MAX_CONTENT_LENGTH = 3 * 1024 * 1024
    PRODUCT_CATEGORIES = [
        ("electronics", "Електроніка"),
        ("computers", "Комп'ютери"),
        ("phones", "Телефони"),
        ("accessories", "Аксесуари"),
        ("other", "Інше"),
    ]
    API_TITLE = "Course Catalog API"
    API_VERSION = "v1"
    OPENAPI_VERSION = "3.0.3"
    OPENAPI_URL_PREFIX = "/api"
    OPENAPI_SWAGGER_UI_PATH = "/swagger-ui"
    OPENAPI_SWAGGER_UI_URL = "https://cdn.jsdelivr.net/npm/swagger-ui-dist/"
    MAIL_SERVER = os.environ.get("MAIL_SERVER", "localhost")
    MAIL_PORT = int(os.environ.get("MAIL_PORT", "25"))
    MAIL_USE_TLS = os.environ.get("MAIL_USE_TLS", "").lower() in {"1", "true", "yes"}
    MAIL_USERNAME = os.environ.get("MAIL_USERNAME")
    MAIL_PASSWORD = os.environ.get("MAIL_PASSWORD")
    MAIL_DEFAULT_SENDER = os.environ.get(
        "MAIL_DEFAULT_SENDER", "noreply@courses.local"
    )
    MAIL_DELIVERY = "smtp"
    RATELIMIT_DEFAULT = []
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")


class DevelopmentConfig(Config):
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///data.sqlite")
    MAIL_DELIVERY = "console"


class TestingConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
    MAIL_SUPPRESS_SEND = True
    RATELIMIT_ENABLED = False


class RateLimitedTestingConfig(TestingConfig):
    RATELIMIT_ENABLED = True


class ProductionConfig(Config):
    DEBUG = False
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL")


config_map = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "testing_limited": RateLimitedTestingConfig,
    "production": ProductionConfig,
}
