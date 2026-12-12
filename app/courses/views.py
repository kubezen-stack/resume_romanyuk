from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import or_

from app import db
from app.products.models import Category
from app.users.decorators import role_required

from . import courses_bp
from .forms import CourseForm, DeleteForm, LessonForm
from .models import Course, Lesson


COURSES_PER_PAGE = 9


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
    course.description = form.description.data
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
    is_teacher = (
        current_user.is_authenticated
        and current_user.role in {"teacher", "admin"}
        and (
            current_user.role == "admin"
            or course.teacher_id == current_user.id
        )
    )
    if not course.is_published and not is_teacher:
        abort(404, description="Курс не знайдено.")
    return render_template(
        "courses/detail.html",
        title=course.title,
        course=course,
        delete_form=DeleteForm(),
    )


@courses_bp.route("/new", methods=["GET", "POST"])
@role_required("teacher", "admin")
def create():
    form = CourseForm()
    if form.validate_on_submit():
        course = Course(teacher_id=current_user.id)
        _apply_course_form(course, form)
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
        db.session.commit()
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
    db.session.delete(course)
    db.session.commit()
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
            content=form.content.data,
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
        lesson.content = form.content.data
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
