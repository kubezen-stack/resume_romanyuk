import re

from flask import abort, flash, make_response, redirect, render_template, request, url_for
from app import bcrypt, db, limiter
from app.forms import CSRFForm
from flask_login import current_user, login_required, login_user, logout_user

from . import users_bp
from .forms import LoginForm, RegistrationForm
from .models import User

COOKIE_KEY_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")
THEMES = ("light", "dark")
THEME_COOKIE = "theme"
PROTECTED_COOKIES = ("session",)

@users_bp.route("/hi/<string:name>")
def greetings(name):
    name = name.upper()
    age = request.args.get("age", None, int)

    return render_template("users/hi.html", title="Greeting Page", name=name, age=age)

@users_bp.route("/admin")
def admin():
    to_url = url_for("users.greetings", name="administrator", age=45, _external=True)
    print(to_url)
    return redirect(to_url)

@users_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("users.profile"))

    form = RegistrationForm()
    if form.validate_on_submit():
        user = User(
            username=form.username.data,
            email=form.email.data,
            password=bcrypt.generate_password_hash(form.password.data).decode("utf-8"),
        )
        db.session.add(user)
        db.session.commit()
        flash("Реєстрація успішна. Тепер можете увійти.", "success")
        return redirect(url_for("users.login"))

    if request.method == "POST":
        flash("Не вдалося зареєструватися: перевірте введені дані.", "error")
    return render_template("users/register.html", title="Реєстрація", form=form)

@users_bp.route("/list")
@login_required
def user_list():
    users = db.session.scalars(db.select(User).order_by(User.id)).all()
    return render_template(
        "users/list.html",
        title=f"Список користувачів ({len(users)})",
        users=users,
    )

@users_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per minute")
def login():
    form = LoginForm()
    if current_user.is_authenticated:
        return redirect(url_for("users.profile"))

    if form.validate_on_submit():
        user = db.session.scalar(
            db.select(User).where(User.username == form.username.data)
        )
        if user is not None and user.check_password(form.password.data):
            login_user(user, remember=form.remember.data)
            flash(f"Ласкаво просимо, {user.username}! Ви успішно увійшли.", "success")
            return redirect(url_for("users.profile"))

        flash("Невірне ім'я користувача або пароль.", "error")
        return redirect(url_for("users.login"))

    return render_template("users/login.html", title="Вхід", form=form)

@users_bp.route("/profile")
@login_required
def profile():
    theme = request.cookies.get(THEME_COOKIE, "light")
    if theme not in THEMES:
        theme = "light"
    return render_template(
        "users/profile.html",
        title="Профіль",
        username=current_user.username,
        theme=theme,
        cookies=request.cookies.items(),
    )


@users_bp.route("/logout", methods=["POST"])
def logout():
    if not CSRFForm().validate_on_submit():
        abort(400, description="Недійсний CSRF-токен.")
    logout_user()
    flash("Ви вийшли з системи.", "info")
    return redirect(url_for("users.login"))

@users_bp.route("/cookies/add", methods=["POST"])
@login_required
def add_cookie():
    if not CSRFForm().validate_on_submit():
        abort(400, description="Недійсний CSRF-токен.")
    key = request.form.get("key", "").strip()
    value = request.form.get("value", "")
    max_age_raw = request.form.get("max_age", "").strip()

    if not COOKIE_KEY_RE.match(key):
        flash("Ключ кукі: лише латиниця, цифри, '_' та '-' (до 64 символів).", "error")
        return redirect(url_for("users.profile"))
    if key in PROTECTED_COOKIES:
        flash(f"Кукі «{key}» змінювати не можна.", "error")
        return redirect(url_for("users.profile"))

    max_age = None
    if max_age_raw:
        if not max_age_raw.isdigit():
            flash("Термін дії має бути цілим числом секунд.", "error")
            return redirect(url_for("users.profile"))
        max_age = int(max_age_raw)

    response = make_response(redirect(url_for("users.profile")))
    response.set_cookie(key, value, max_age=max_age)
    term = f"{max_age} с" if max_age is not None else "до закриття браузера"
    flash(f"Кукі «{key}» додано (термін дії: {term}).", "success")
    return response


@users_bp.route("/cookies/delete", methods=["POST"])
@login_required
def delete_cookie():
    if not CSRFForm().validate_on_submit():
        abort(400, description="Недійсний CSRF-токен.")
    key = request.form.get("key", "").strip()

    if key in PROTECTED_COOKIES:
        flash(f"Кукі «{key}» видаляти не можна.", "error")
        return redirect(url_for("users.profile"))
    if key not in request.cookies:
        flash(f"Кукі з ключем «{key}» не знайдено.", "warning")
        return redirect(url_for("users.profile"))

    response = make_response(redirect(url_for("users.profile")))
    response.delete_cookie(key)
    flash(f"Кукі «{key}» видалено.", "success")
    return response


@users_bp.route("/cookies/delete-all", methods=["POST"])
@login_required
def delete_all_cookies():
    if not CSRFForm().validate_on_submit():
        abort(400, description="Недійсний CSRF-токен.")
    response = make_response(redirect(url_for("users.profile")))
    removed = 0
    for key in request.cookies:
        if key not in PROTECTED_COOKIES:
            response.delete_cookie(key)
            removed += 1
    flash(f"Видалено кукі: {removed}.", "success" if removed else "warning")
    return response

@users_bp.route("/theme/<string:scheme>")
@login_required
def set_theme(scheme):
    if scheme not in THEMES:
        abort(404)
    response = make_response(redirect(url_for("users.profile")))
    response.set_cookie(THEME_COOKIE, scheme, max_age=60 * 60 * 24 * 365)
    flash(f"Кольорову схему змінено: {'темна' if scheme == 'dark' else 'світла'}.", "success")
    return response
