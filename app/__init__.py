import os
import logging
from dotenv import load_dotenv
from flask import Flask, abort, flash, redirect, render_template, request, url_for
from sqlalchemy import MetaData
from flask_bcrypt import Bcrypt
from flask_ckeditor import CKEditor
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import LoginManager
from flask_mail import Mail
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from flask_wtf.csrf import CSRFProtect, validate_csrf
from flask_admin import Admin, AdminIndexView
from flask_admin.contrib.sqla import ModelView
from flask_login import current_user
from sqlalchemy.orm import DeclarativeBase
from wtforms.validators import ValidationError

load_dotenv()

from .config import config_map

class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        "ix": 'ix_%(column_0_label)s',
        "uq": "uq_%(table_name)s_%(column_0_name)s",
        "ck": "ck_%(table_name)s_%(constraint_name)s",
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
        "pk": "pk_%(table_name)s"
    })

db = SQLAlchemy(model_class=Base)
migrate = Migrate()
bcrypt = Bcrypt()
login_manager = LoginManager()
csrf = CSRFProtect()
ckeditor = CKEditor()
mail = Mail()
limiter = Limiter(key_func=get_remote_address, default_limits=[])


class AdminAccessMixin:
    def is_accessible(self) -> bool:
        return current_user.is_authenticated and current_user.role == "admin"

    def inaccessible_callback(self, name, **kwargs):
        if not current_user.is_authenticated:
            flash("Увійдіть як адміністратор для доступу до панелі.", "warning")
            return redirect(url_for("users.login", next="/admin/"))
        abort(403)


class SecureAdminIndexView(AdminAccessMixin, AdminIndexView):
    pass


class SecureModelView(AdminAccessMixin, ModelView):
    page_size = 50
    column_exclude_list = ("password",)
    form_excluded_columns = ("password",)


class CourseCategoryAdminView(SecureModelView):
    column_list = ("name",)
    form_columns = ("name",)


class ReviewAdminView(SecureModelView):
    column_labels = {
        "user": "Користувач",
        "course": "Курс",
        "rating": "Оцінка",
        "text": "Відгук",
    }


def create_app(config_name: str = os.environ.get("FLASK_CONFIG", "development")) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_map[config_name])
    if config_name == "production":
        if not app.config.get("SECRET_KEY") or app.config["SECRET_KEY"] in {
            "dev-secret-key",
            "change-me",
        }:
            raise RuntimeError("Set a unique SECRET_KEY for production.")
        if not app.config.get("SQLALCHEMY_DATABASE_URI"):
            raise RuntimeError("Set DATABASE_URL for production.")
    app.logger.setLevel(logging.INFO)

    print(f"Running in config: {config_name}")

    db.init_app(app)
    migrate.init_app(app, db)
    csrf.init_app(app)
    ckeditor.init_app(app)
    mail.init_app(app)
    limiter.init_app(app)
    bcrypt.init_app(app)
    login_manager.login_view = "users.login"
    login_manager.login_message = "Please log in to access this page."
    login_manager.login_message_category = "warning"
    login_manager.init_app(app)

    from .posts import post_bp
    from .users import users_bp
    from .courses import courses_bp
    from .api import api_bp, api
    from .courses.models import (
        Category,
        Course,
        Enrollment,
        Lesson,
        LessonProgress,
        Review,
    )
    from .users.models import User
    from .views import main

    app.register_blueprint(main)
    app.register_blueprint(users_bp)
    app.register_blueprint(post_bp, url_prefix="/post")
    app.register_blueprint(courses_bp)
    api.init_app(app)
    api.register_blueprint(api_bp)
    admin = Admin(
        app,
        name="Керування курсами",
        index_view=SecureAdminIndexView(url="/admin", endpoint="admin"),
    )
    for model, label in (
        (User, "Користувачі"),
        (Category, "Категорії"),
        (Course, "Курси"),
        (Lesson, "Уроки"),
        (Enrollment, "Записи на курси"),
        (LessonProgress, "Прогрес уроків"),
        (Review, "Відгуки"),
    ):
        view_class = {
            Category: CourseCategoryAdminView,
            Review: ReviewAdminView,
        }.get(model, SecureModelView)
        admin.add_view(view_class(model, db, name=label))

    @app.before_request
    def protect_admin_mutations():
        if request.path.startswith("/admin/") and request.method in {
            "POST", "PUT", "PATCH", "DELETE"
        }:
            try:
                validate_csrf(
                    request.form.get("csrf_token")
                    or request.headers.get("X-CSRFToken")
                )
            except ValidationError:
                abort(400, description="Недійсний CSRF-токен.")

    @app.get("/health")
    def health():
        db.session.execute(db.text("SELECT 1"))
        return {"status": "ok"}

    @app.errorhandler(403)
    def forbidden(error):
        app.logger.warning("Forbidden request: %s %s", request.method, request.path)
        return render_template("403.html"), 403

    @app.errorhandler(404)
    def not_found(error):
        app.logger.info("Page not found: %s %s", request.method, request.path)
        return render_template("404.html"), 404

    @app.errorhandler(500)
    def internal_error(error):
        db.session.rollback()
        app.logger.exception("Unhandled application error")
        return render_template("500.html"), 500

    return app
