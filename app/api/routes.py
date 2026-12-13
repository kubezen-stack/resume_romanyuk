from flask import request
from flask_login import current_user
from flask_smorest import abort
from flask_wtf.csrf import validate_csrf
from sqlalchemy import func, or_
from wtforms.validators import ValidationError

from app import db
from app.courses.models import Course, Enrollment, Lesson, LessonProgress, Review
from app.courses.sanitization import sanitize_html
from app.notifications import send_notification

from . import api_bp
from .schemas import (
    CourseDetailSchema,
    CourseSummarySchema,
    EnrollmentSchema,
    ProgressSchema,
    ReviewInputSchema,
    ReviewSchema,
)


def _require_user(role: str | None = None) -> None:
    if not current_user.is_authenticated:
        abort(401, message="Authentication required.")
    if role and current_user.role != role:
        abort(403, message="This action is not permitted for your role.")


def _require_csrf_header() -> None:
    try:
        validate_csrf(request.headers.get("X-CSRFToken"))
    except ValidationError:
        abort(400, message="A valid X-CSRFToken header is required.")


def _get_course_or_404(course_id: int) -> Course:
    course = db.session.get(Course, course_id)
    if course is None or (
        not course.is_published
        and not (
            current_user.is_authenticated
            and (
                current_user.role == "admin"
                or (
                    current_user.role == "teacher"
                    and course.teacher_id == current_user.id
                )
            )
        )
    ):
        abort(404, message="Course not found.")
    return course


def _is_enrolled(course_id: int) -> bool:
    return db.session.scalar(
        db.select(Enrollment.id).where(
            Enrollment.user_id == current_user.id,
            Enrollment.course_id == course_id,
        )
    ) is not None


def _progress_percent(course_id: int) -> int:
    total = db.session.scalar(
        db.select(func.count(Lesson.id)).where(Lesson.course_id == course_id)
    )
    if not total:
        return 0
    completed = db.session.scalar(
        db.select(func.count(LessonProgress.id))
        .join(Lesson, Lesson.id == LessonProgress.lesson_id)
        .where(
            Lesson.course_id == course_id,
            LessonProgress.user_id == current_user.id,
        )
    )
    return round(completed * 100 / total)


@api_bp.route("/courses")
@api_bp.response(200, CourseSummarySchema(many=True))
def list_courses():
    query = db.select(Course).where(Course.is_published.is_(True))
    search = request.args.get("q", "").strip()
    if search:
        pattern = f"%{search}%"
        query = query.where(
            or_(Course.title.ilike(pattern), Course.description.ilike(pattern))
        )
    category_id = request.args.get("category", type=int)
    if category_id:
        query = query.where(Course.category_id == category_id)
    courses = db.session.scalars(
        query.order_by(Course.created_at.desc(), Course.id.desc())
    ).all()
    return [
        {
            "id": course.id,
            "title": course.title,
            "description": sanitize_html(course.description),
            "teacher_id": course.teacher_id,
            "category_id": course.category_id,
            "is_published": course.is_published,
            "created_at": course.created_at,
        }
        for course in courses
    ]


@api_bp.route("/courses/<int:course_id>")
@api_bp.response(200, CourseDetailSchema)
def get_course(course_id: int):
    course = _get_course_or_404(course_id)
    return {
        "id": course.id,
        "title": course.title,
        "description": sanitize_html(course.description),
        "teacher_id": course.teacher_id,
        "category_id": course.category_id,
        "is_published": course.is_published,
        "created_at": course.created_at,
        "lessons": [
            {"id": lesson.id, "title": lesson.title, "position": lesson.position}
            for lesson in course.lessons
        ],
    }


@api_bp.route("/courses/<int:course_id>/enroll", methods=["POST"])
@api_bp.doc(
    parameters=[
        {
            "in": "header",
            "name": "X-CSRFToken",
            "required": True,
            "schema": {"type": "string"},
            "description": "Token from the page's csrf-token meta tag.",
        }
    ]
)
@api_bp.response(201, EnrollmentSchema)
def enroll_course(course_id: int):
    _require_user("student")
    _require_csrf_header()
    course = _get_course_or_404(course_id)
    enrollment = db.session.scalar(
        db.select(Enrollment).where(
            Enrollment.user_id == current_user.id,
            Enrollment.course_id == course.id,
        )
    )
    if enrollment is None:
        db.session.add(Enrollment(user_id=current_user.id, course_id=course.id))
        db.session.commit()
        send_notification(
            "Новий запис на курс",
            [course.teacher.email],
            f"Користувач {current_user.username} записався на курс «{course.title}».",
        )
    return {"course_id": course.id, "enrolled": True}


@api_bp.route(
    "/courses/<int:course_id>/lessons/<int:lesson_id>/complete",
    methods=["POST"],
)
@api_bp.doc(
    parameters=[
        {
            "in": "header",
            "name": "X-CSRFToken",
            "required": True,
            "schema": {"type": "string"},
            "description": "Token from the page's csrf-token meta tag.",
        }
    ]
)
@api_bp.response(200, ProgressSchema)
def complete_lesson(course_id: int, lesson_id: int):
    _require_user("student")
    _require_csrf_header()
    course = _get_course_or_404(course_id)
    if not _is_enrolled(course.id):
        abort(403, message="Enroll in the course before completing lessons.")
    lesson = db.session.scalar(
        db.select(Lesson).where(
            Lesson.id == lesson_id, Lesson.course_id == course.id
        )
    )
    if lesson is None:
        abort(404, message="Lesson not found.")
    progress = db.session.scalar(
        db.select(LessonProgress).where(
            LessonProgress.user_id == current_user.id,
            LessonProgress.lesson_id == lesson.id,
        )
    )
    if progress is None:
        db.session.add(
            LessonProgress(user_id=current_user.id, lesson_id=lesson.id)
        )
        db.session.commit()
    return {
        "lesson_id": lesson.id,
        "completed": True,
        "progress_percent": _progress_percent(course.id),
    }


@api_bp.route("/courses/<int:course_id>/reviews", methods=["POST"])
@api_bp.doc(
    parameters=[
        {
            "in": "header",
            "name": "X-CSRFToken",
            "required": True,
            "schema": {"type": "string"},
            "description": "Token from the page's csrf-token meta tag.",
        }
    ]
)
@api_bp.arguments(ReviewInputSchema)
@api_bp.response(201, ReviewSchema)
def create_review(data, course_id: int):
    _require_user("student")
    _require_csrf_header()
    course = _get_course_or_404(course_id)
    if not _is_enrolled(course.id):
        abort(403, message="Enroll in the course before reviewing it.")
    review = db.session.scalar(
        db.select(Review).where(
            Review.user_id == current_user.id,
            Review.course_id == course.id,
        )
    )
    if review is None:
        review = Review(
            user_id=current_user.id,
            course_id=course.id,
            rating=data["rating"],
            text=sanitize_html(data["text"]),
        )
        db.session.add(review)
        notify_teacher = True
    else:
        review.rating = data["rating"]
        review.text = sanitize_html(data["text"])
        notify_teacher = False
    db.session.commit()
    if notify_teacher:
        send_notification(
            "Новий відгук на курс",
            [course.teacher.email],
            (
                f"Користувач {current_user.username} залишив оцінку "
                f"{review.rating}/5 для курсу «{course.title}»."
            ),
        )
    return review
