import logging
import re

import pytest

from app import bcrypt, create_app, db, limiter
from app.courses.models import Course, Enrollment, Lesson, LessonProgress
from app.users.models import User


@pytest.fixture
def app(tmp_path):
    application = create_app("testing")
    application.config.update(
        PRODUCTS_DB_FILE=str(tmp_path / "products.json"),
        RATELIMIT_ENABLED=True,
        MAIL_DELIVERY="console",
    )

    @application.get("/test-unhandled-error")
    def unhandled_error():
        raise RuntimeError("expected test error")

    with application.app_context():
        db.create_all()
    yield application
    with application.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def limited_client(tmp_path):
    application = create_app("testing_limited")
    application.config["PRODUCTS_DB_FILE"] = str(tmp_path / "limited-products.json")
    with application.app_context():
        db.create_all()
    yield application.test_client()
    with application.app_context():
        db.session.remove()
        db.drop_all()


def create_user(app, username: str, role: str = "student") -> int:
    with app.app_context():
        user = User(
            username=username,
            email=f"{username}@example.com",
            password=bcrypt.generate_password_hash("StrongPass123").decode(),
            role=role,
        )
        db.session.add(user)
        db.session.commit()
        return user.id


def login(client, username: str):
    return client.post(
        "/users/login",
        data={"username": username, "password": "StrongPass123"},
    )


def create_course(app, teacher_id: int) -> int:
    with app.app_context():
        course = Course(
            title="DevOps Introduction",
            description="An introduction to DevOps.",
            teacher_id=teacher_id,
            is_published=True,
        )
        db.session.add(course)
        db.session.commit()
        return course.id


def get_csrf_token(client) -> str:
    response = client.get("/courses")
    return re.search(
        rb'<meta name="csrf-token" content="([^"]+)"', response.data
    ).group(1).decode()


@pytest.mark.parametrize("role", ["student", "teacher"])
def test_admin_panel_denies_non_admin_roles(app, client, role):
    create_user(app, role, role)
    assert client.get("/admin/").status_code == 302
    login(client, role)
    response = client.get("/admin/")
    assert response.status_code == 403
    assert b"403" in response.data


def test_admin_panel_and_model_views_allow_admin_only(app, client):
    create_user(app, "admin_user", "admin")
    login(client, "admin_user")

    dashboard = client.get("/admin/")
    users_page = client.get("/admin/user/")
    csrf_token = re.search(
        rb'name="csrf_token" value="([^"]+)"', users_page.data
    ).group(1).decode()
    rejected_mutation = client.post("/admin/user/new/", data={})
    accepted_csrf = client.post(
        "/admin/user/new/", data={"csrf_token": csrf_token}
    )

    assert dashboard.status_code == 200
    assert users_page.status_code == 200
    assert b"admin_user" in users_page.data
    assert b"password" not in users_page.data.lower()
    assert rejected_mutation.status_code == 400
    assert accepted_csrf.status_code == 200


def test_login_is_rate_limited(limited_client):
    limiter.reset()
    responses = [
        limited_client.post(
            "/users/login",
            data={"username": "missing", "password": "incorrect"},
        )
        for _ in range(6)
    ]

    assert all(response.status_code == 302 for response in responses[:5])
    assert responses[5].status_code == 429


def test_enrollment_and_review_notifications_are_logged(app, client, caplog):
    teacher_id = create_user(app, "teacher", "teacher")
    create_user(app, "student")
    course_id = create_course(app, teacher_id)
    login(client, "student")
    caplog.set_level(logging.INFO, logger=app.logger.name)

    enrollment = client.post(f"/courses/{course_id}/enroll")
    review = client.post(
        f"/courses/{course_id}/reviews",
        data={"rating": "5", "text": "Great course"},
    )

    assert enrollment.status_code == 302
    assert review.status_code == 302
    assert "Новий запис на курс" in caplog.text
    assert "Новий відгук на курс" in caplog.text
    assert "teacher@example.com" in caplog.text


def test_api_enrollment_and_progress_are_idempotent(app, client):
    teacher_id = create_user(app, "teacher", "teacher")
    create_user(app, "student")
    course_id = create_course(app, teacher_id)
    with app.app_context():
        lesson = Lesson(
            course_id=course_id,
            title="CI/CD",
            content="Lesson content",
            position=1,
        )
        db.session.add(lesson)
        db.session.commit()
        lesson_id = lesson.id

    login(client, "student")
    csrf_token = get_csrf_token(client)
    headers = {"X-CSRFToken": csrf_token}
    enrolled = client.post(
        f"/api/courses/{course_id}/enroll", headers=headers
    )
    enrolled_again = client.post(
        f"/api/courses/{course_id}/enroll", headers=headers
    )
    progress = client.post(
        f"/api/courses/{course_id}/lessons/{lesson_id}/complete",
        headers=headers,
    )
    progress_again = client.post(
        f"/api/courses/{course_id}/lessons/{lesson_id}/complete",
        headers=headers,
    )

    assert enrolled.status_code == enrolled_again.status_code == 201
    assert progress.status_code == progress_again.status_code == 200
    assert progress.json["progress_percent"] == 100
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count(Enrollment.id))) == 1
        assert db.session.scalar(db.select(db.func.count(LessonProgress.id))) == 1


def test_error_pages_and_error_logging(app, client, caplog):
    create_user(app, "student")
    login(client, "student")
    caplog.set_level(logging.INFO, logger=app.logger.name)

    forbidden = client.get("/courses/new")
    missing = client.get("/does-not-exist")

    assert forbidden.status_code == 403
    assert "Доступ заборонено".encode() in forbidden.data
    assert missing.status_code == 404
    assert "Forbidden request" in caplog.text
    assert "Page not found" in caplog.text

    app.config["PROPAGATE_EXCEPTIONS"] = False
    with caplog.at_level(logging.ERROR, logger=app.logger.name):
        response = client.get("/test-unhandled-error")

    assert response.status_code == 500
    assert "Внутрішня помилка сервера".encode() in response.data
    assert "Unhandled application error" in caplog.text
