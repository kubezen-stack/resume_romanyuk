import os
import uuid

from flask import (
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from flask_login import current_user, login_required
from markupsafe import Markup
from sqlalchemy import func, or_

from app import db
from app.notifications import send_notification
from app.products.models import Category
from app.users.decorators import role_required

from . import courses_bp
from .forms import CourseForm, DeleteForm, LessonForm, ReviewForm
from .models import Course, Enrollment, Lesson, LessonProgress, Review
from .sanitization import sanitize_html


COURSES_PER_PAGE = 9


@courses_bp.app_template_filter("safe_course_html")
def safe_course_html(value: str) -> Markup:
    return Markup(sanitize_html(value))


def _save_course_image(file_storage) -> str:
    extension = ".png" if file_storage.mimetype == "image/png" else ".jpg"
    filename = f"{uuid.uuid4().hex}{extension}"
    folder = current_app.config["COURSE_UPLOAD_FOLDER"]
    os.makedirs(folder, exist_ok=True)
    file_storage.save(os.path.join(folder, filename))
    return filename


def _delete_course_image(filename: str) -> None:
    if not filename or os.path.basename(filename) != filename:
        return
    path = os.path.join(current_app.config["COURSE_UPLOAD_FOLDER"], filename)
    if os.path.isfile(path):
        os.remove(path)


def _is_enrolled(course_id: int) -> bool:
    return current_user.is_authenticated and db.session.scalar(
        db.select(Enrollment.id).where(
            Enrollment.user_id == current_user.id,
            Enrollment.course_id == course_id,
        )
    ) is not None


def _is_course_owner(course: Course) -> bool:
    return current_user.is_authenticated and (
        current_user.role == "admin"
        or (
            current_user.role == "teacher"
            and course.teacher_id == current_user.id
        )
    )


def _course_progress(course: Course) -> tuple[set[int], int]:
    lesson_ids = [lesson.id for lesson in course.lessons]
    if not lesson_ids:
        return set(), 0
    completed = set(
        db.session.scalars(
            db.select(LessonProgress.lesson_id).where(
                LessonProgress.user_id == current_user.id,
                LessonProgress.lesson_id.in_(lesson_ids),
            )
        ).all()
    )
    return completed, round(len(completed) * 100 / len(lesson_ids))


def _get_course_or_404(course_id: int) -> Course:
    course = db.session.get(Course, course_id)
    if course is None:
        abort(404, description="Курс не знайдено.")
    return course


def _require_course_access(course: Course) -> None:
    if current_user.role != "admin" and course.teacher_id != current_user.id:
        abort(403)


def _get_lesson_or_404(course: Course, lesson_id: int) -> Lesson:
    lesson = db.session.scalar(
        db.select(Lesson).where(
            Lesson.id == lesson_id,
            Lesson.course_id == course.id,
        )
    )
    if lesson is None:
        abort(404, description="Урок не знайдено.")
    return lesson


def _category_for_name(name: str) -> Category | None:
    if not name:
        return None

    category = db.session.scalar(
        db.select(Category).where(db.func.lower(Category.name) == name.lower())
    )
    if category is None:
        category = Category(name=name)
        db.session.add(category)
        db.session.flush()
    return category


def _apply_course_form(course: Course, form: CourseForm) -> None:
    course.title = form.title.data
    course.description = sanitize_html(form.description.data)
    course.category = _category_for_name(form.category_name.data)
    course.is_published = form.is_published.data


@courses_bp.route("")
def catalog():
    query = db.select(Course)
    if not current_user.is_authenticated or current_user.role == "student":
        query = query.where(Course.is_published.is_(True))
    elif current_user.role == "teacher":
        query = query.where(
            or_(
                Course.is_published.is_(True),
                Course.teacher_id == current_user.id,
            )
        )

    search = request.args.get("q", "").strip()
    if search:
        pattern = f"%{search}%"
        query = query.where(
            or_(Course.title.ilike(pattern), Course.description.ilike(pattern))
        )

    category_id = request.args.get("category", type=int)
    if category_id:
        query = query.where(Course.category_id == category_id)

    page = db.paginate(
        query.order_by(Course.created_at.desc(), Course.id.desc()),
        page=request.args.get("page", 1, type=int),
        per_page=COURSES_PER_PAGE,
        error_out=False,
    )
    categories = db.session.scalars(
        db.select(Category).order_by(Category.name)
    ).all()
    return render_template(
        "courses/catalog.html",
        title="Каталог курсів",
        courses=page,
        categories=categories,
        search=search,
        selected_category=category_id,
    )


@courses_bp.route("/<int:course_id>")
def detail(course_id: int):
    course = _get_course_or_404(course_id)
    owner = _is_course_owner(course)
    enrolled = _is_enrolled(course.id)
    if not course.is_published and not owner:
        abort(404, description="Курс не знайдено.")
    completed_lesson_ids, progress_percent = (
        _course_progress(course)
        if enrolled
        else (set(), 0)
    )
    average_rating = db.session.scalar(
        db.select(func.avg(Review.rating)).where(Review.course_id == course.id)
    )
    my_review = None
    can_review = False
    if current_user.is_authenticated and current_user.role == "student" and enrolled:
        my_review = db.session.scalar(
            db.select(Review).where(
                Review.course_id == course.id,
                Review.user_id == current_user.id,
            )
        )
        can_review = True
    return render_template(
        "courses/detail.html",
        title=course.title,
        course=course,
        delete_form=DeleteForm(),
        review_form=ReviewForm(obj=my_review),
        enrolled=enrolled,
        owner=owner,
        completed_lesson_ids=completed_lesson_ids,
        progress_percent=progress_percent,
        average_rating=round(average_rating, 1) if average_rating else None,
        can_review=can_review,
    )


@courses_bp.route("/new", methods=["GET", "POST"])
@role_required("teacher", "admin")
def create():
    form = CourseForm()
    if form.validate_on_submit():
        course = Course(teacher_id=current_user.id)
        _apply_course_form(course, form)
        if form.image.data:
            course.image = _save_course_image(form.image.data)
        db.session.add(course)
        db.session.commit()
        flash(f"Курс «{course.title}» створено.", "success")
        return redirect(url_for("courses.detail", course_id=course.id))
    if request.method == "POST":
        flash("Курс не збережено: перевірте введені дані.", "error")
    return render_template(
        "courses/course_form.html", title="Новий курс", form=form
    )


@courses_bp.route("/<int:course_id>/edit", methods=["GET", "POST"])
@role_required("teacher", "admin")
def edit(course_id: int):
    course = _get_course_or_404(course_id)
    _require_course_access(course)
    form = CourseForm(
        data={
            "title": course.title,
            "description": course.description,
            "category_name": course.category.name if course.category else "",
            "is_published": course.is_published,
        }
    )
    if form.validate_on_submit():
        _apply_course_form(course, form)
        if form.image.data:
            old_image = course.image
            course.image = _save_course_image(form.image.data)
        else:
            old_image = None
        db.session.commit()
        if old_image:
            _delete_course_image(old_image)
        flash(f"Курс «{course.title}» оновлено.", "success")
        return redirect(url_for("courses.detail", course_id=course.id))
    if request.method == "POST":
        flash("Курс не збережено: перевірте введені дані.", "error")
    return render_template(
        "courses/course_form.html",
        title=f"Редагування: {course.title}",
        form=form,
        course=course,
    )


@courses_bp.route("/<int:course_id>/delete", methods=["POST"])
@role_required("teacher", "admin")
def delete(course_id: int):
    course = _get_course_or_404(course_id)
    _require_course_access(course)
    form = DeleteForm()
    if not form.validate_on_submit():
        abort(400, description="Недійсний запит на видалення курсу.")
    title = course.title
    image = course.image
    db.session.delete(course)
    db.session.commit()
    _delete_course_image(image)
    flash(f"Курс «{title}» видалено.", "success")
    return redirect(url_for("courses.catalog"))


@courses_bp.route("/<int:course_id>/lessons/new", methods=["GET", "POST"])
@role_required("teacher", "admin")
def create_lesson(course_id: int):
    course = _get_course_or_404(course_id)
    _require_course_access(course)
    form = LessonForm()
    if form.validate_on_submit():
        lesson = Lesson(
            course=course,
            title=form.title.data,
            content=sanitize_html(form.content.data),
            position=form.position.data,
        )
        db.session.add(lesson)
        db.session.commit()
        flash(f"Урок «{lesson.title}» створено.", "success")
        return redirect(url_for("courses.detail", course_id=course.id))
    if request.method == "POST":
        flash("Урок не збережено: перевірте введені дані.", "error")
    return render_template(
        "courses/lesson_form.html",
        title=f"Новий урок: {course.title}",
        form=form,
        course=course,
    )


@courses_bp.route(
    "/<int:course_id>/lessons/<int:lesson_id>/edit", methods=["GET", "POST"]
)
@role_required("teacher", "admin")
def edit_lesson(course_id: int, lesson_id: int):
    course = _get_course_or_404(course_id)
    _require_course_access(course)
    lesson = _get_lesson_or_404(course, lesson_id)
    form = LessonForm(
        data={
            "title": lesson.title,
            "content": lesson.content,
            "position": lesson.position,
        }
    )
    if form.validate_on_submit():
        lesson.title = form.title.data
        lesson.content = sanitize_html(form.content.data)
        lesson.position = form.position.data
        db.session.commit()
        flash(f"Урок «{lesson.title}» оновлено.", "success")
        return redirect(url_for("courses.detail", course_id=course.id))
    if request.method == "POST":
        flash("Урок не збережено: перевірте введені дані.", "error")
    return render_template(
        "courses/lesson_form.html",
        title=f"Редагування: {lesson.title}",
        form=form,
        course=course,
        lesson=lesson,
    )


@courses_bp.route(
    "/<int:course_id>/lessons/<int:lesson_id>/delete", methods=["POST"]
)
@role_required("teacher", "admin")
def delete_lesson(course_id: int, lesson_id: int):
    course = _get_course_or_404(course_id)
    _require_course_access(course)
    lesson = _get_lesson_or_404(course, lesson_id)
    form = DeleteForm()
    if not form.validate_on_submit():
        abort(400, description="Недійсний запит на видалення уроку.")
    db.session.delete(lesson)
    db.session.commit()
    flash("Урок видалено.", "success")
    return redirect(url_for("courses.detail", course_id=course.id))


@courses_bp.route("/uploads/<path:filename>")
def uploaded_image(filename: str):
    return send_from_directory(current_app.config["COURSE_UPLOAD_FOLDER"], filename)


@courses_bp.route("/<int:course_id>/enroll", methods=["POST"])
@role_required("student")
def enroll(course_id: int):
    course = _get_course_or_404(course_id)
    if not course.is_published:
        abort(404, description="Курс не знайдено.")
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
        flash(f"Ви записалися на курс «{course.title}».", "success")
    else:
        flash("Ви вже записані на цей курс.", "info")
    return redirect(url_for("courses.detail", course_id=course.id))


@courses_bp.route("/<int:course_id>/lessons/<int:lesson_id>")
@login_required
def lesson_detail(course_id: int, lesson_id: int):
    course = _get_course_or_404(course_id)
    lesson = _get_lesson_or_404(course, lesson_id)
    owner = _is_course_owner(course)
    enrolled = _is_enrolled(course.id)
    if not course.is_published and not owner:
        abort(404, description="Курс не знайдено.")
    if not owner and not enrolled:
        abort(403)

    completed = db.session.scalar(
        db.select(LessonProgress.id).where(
            LessonProgress.user_id == current_user.id,
            LessonProgress.lesson_id == lesson.id,
        )
    ) is not None
    return render_template(
        "courses/lesson_detail.html",
        title=lesson.title,
        course=course,
        lesson=lesson,
        completed=completed,
        progress_percent=_course_progress(course)[1] if enrolled else 0,
    )


@courses_bp.route("/<int:course_id>/reviews", methods=["POST"])
@role_required("student")
def submit_review(course_id: int):
    course = _get_course_or_404(course_id)
    if not course.is_published:
        abort(404, description="Курс не знайдено.")
    if not _is_enrolled(course.id):
        abort(403)

    form = ReviewForm()
    if not form.validate_on_submit():
        flash("Відгук не збережено: перевірте оцінку та текст.", "error")
        return redirect(url_for("courses.detail", course_id=course.id))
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
            rating=form.rating.data,
            text=sanitize_html(form.text.data),
        )
        db.session.add(review)
        notify_teacher = True
    else:
        review.rating = form.rating.data
        review.text = sanitize_html(form.text.data)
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
    flash("Дякуємо за відгук!", "success")
    return redirect(url_for("courses.detail", course_id=course.id))
