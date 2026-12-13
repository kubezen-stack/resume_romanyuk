import io
import re
import tempfile
import unittest
from pathlib import Path

from app import bcrypt, create_app, db
from app.courses.models import (
    Category,
    Course,
    Enrollment,
    Lesson,
    LessonProgress,
    Review,
)
from app.users.models import User
from PIL import Image


class CoursesTestCase(unittest.TestCase):
    def setUp(self):
        self.upload_dir = tempfile.TemporaryDirectory()
        self.app = create_app("testing")
        self.app.config["COURSE_UPLOAD_FOLDER"] = self.upload_dir.name
        self.client = self.app.test_client()
        with self.app.app_context():
            db.create_all()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()
        self.upload_dir.cleanup()

    def create_user(self, username, role="student"):
        with self.app.app_context():
            user = User(
                username=username,
                email=f"{username}@example.com",
                password=bcrypt.generate_password_hash("StrongPass123").decode(),
                role=role,
            )
            db.session.add(user)
            db.session.commit()
            return user.id

    def login(self, username):
        return self.client.post(
            "/users/login",
            data={"username": username, "password": "StrongPass123"},
        )

    def csrf_token(self):
        page = self.client.get("/courses")
        return re.search(
            rb'<meta name="csrf-token" content="([^"]+)"', page.data
        ).group(1).decode()

    def create_course(self, teacher_id, **overrides):
        values = {
            "title": "Flask Basics",
            "description": "A course about Flask.",
            "teacher_id": teacher_id,
            "is_published": True,
        }
        values.update(overrides)
        with self.app.app_context():
            course = Course(**values)
            db.session.add(course)
            db.session.commit()
            return course.id

    def test_registration_role_defaults_to_student(self):
        self.client.post(
            "/users/register",
            data={
                "username": "new_student",
                "email": "new_student@example.com",
                "password": "StrongPass123",
                "confirm_password": "StrongPass123",
            },
        )
        with self.app.app_context():
            user = db.session.scalar(
                db.select(User).where(User.username == "new_student")
            )
            self.assertEqual(user.role, "student")
            self.assertEqual(user.bio, "")

    def test_course_creation_requires_teacher_role(self):
        self.create_user("student")
        self.login("student")
        response = self.client.get("/courses/new")
        self.assertEqual(response.status_code, 403)

    def test_teacher_can_create_course_and_lesson(self):
        teacher_id = self.create_user("teacher", role="teacher")
        self.login("teacher")
        response = self.client.post(
            "/courses/new",
            data={
                "title": "Flask Basics",
                "description": "Learn to build web applications with Flask.",
                "category_name": "Python",
                "is_published": "y",
            },
        )
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            course = db.session.scalar(
                db.select(Course).where(Course.teacher_id == teacher_id)
            )
            self.assertEqual(course.category.name, "Python")
            self.assertTrue(course.is_published)
            course_id = course.id

        response = self.client.post(
            f"/courses/{course_id}/lessons/new",
            data={
                "title": "First lesson",
                "content": "Lesson material.",
                "position": "2",
            },
        )
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            lesson = db.session.scalar(
                db.select(Lesson).where(Lesson.course_id == course_id)
            )
            self.assertEqual(lesson.position, 2)

    def test_teacher_cannot_edit_another_teachers_course(self):
        owner_id = self.create_user("owner", role="teacher")
        course_id = self.create_course(owner_id)
        self.create_user("other_teacher", role="teacher")
        self.login("other_teacher")

        response = self.client.get(f"/courses/{course_id}/edit")
        self.assertEqual(response.status_code, 403)

    def test_teacher_can_edit_and_delete_course_and_lesson(self):
        teacher_id = self.create_user("teacher", role="teacher")
        course_id = self.create_course(teacher_id)
        self.login("teacher")
        self.client.post(
            f"/courses/{course_id}/lessons/new",
            data={
                "title": "First lesson",
                "content": "Lesson material.",
                "position": "1",
            },
        )
        with self.app.app_context():
            lesson_id = db.session.scalar(
                db.select(Lesson.id).where(Lesson.course_id == course_id)
            )

        response = self.client.post(
            f"/courses/{course_id}/edit",
            data={
                "title": "Updated Flask",
                "description": "Updated description.",
                "category_name": "",
                "is_published": "y",
            },
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.post(
            f"/courses/{course_id}/lessons/{lesson_id}/delete"
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.post(f"/courses/{course_id}/delete")
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            self.assertIsNone(db.session.get(Course, course_id))
            self.assertIsNone(db.session.get(Lesson, lesson_id))

    def test_catalog_search_and_category_filter(self):
        teacher_id = self.create_user("teacher", role="teacher")
        with self.app.app_context():
            python = Category(name="Python")
            sql = Category(name="SQL")
            db.session.add_all([python, sql])
            db.session.flush()
            python_category_id = python.id
            db.session.add_all(
                [
                    Course(
                        title="Flask Basics",
                        description="Build a web app",
                        teacher_id=teacher_id,
                        category=python,
                        is_published=True,
                    ),
                    Course(
                        title="SQL Essentials",
                        description="Query data",
                        teacher_id=teacher_id,
                        category=sql,
                        is_published=True,
                    ),
                ]
            )
            db.session.commit()

        response = self.client.get(
            f"/courses?q=Flask&category={python_category_id}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Flask Basics", response.data)
        self.assertNotIn(b"SQL Essentials", response.data)

    def test_catalog_paginates_results(self):
        teacher_id = self.create_user("teacher", role="teacher")
        with self.app.app_context():
            db.session.add_all(
                [
                    Course(
                        title=f"Course {number}",
                        description="Course description",
                        teacher_id=teacher_id,
                        is_published=True,
                    )
                    for number in range(11)
                ]
            )
            db.session.commit()

        first_page = self.client.get("/courses")
        second_page = self.client.get("/courses?page=2")
        self.assertEqual(first_page.status_code, 200)
        self.assertIn(b"1 / 2", first_page.data)
        self.assertEqual(second_page.status_code, 200)
        self.assertIn(b"2 / 2", second_page.data)

    def test_csrf_protects_post_routes(self):
        self.app.config["WTF_CSRF_ENABLED"] = True
        response = self.client.post("/users/logout")
        self.assertEqual(response.status_code, 400)
        response = self.client.post("/users/logout", data={"csrf_token": self.csrf_token()})
        self.assertEqual(response.status_code, 302)

    def test_enrollment_and_lesson_progress_api(self):
        self.create_user("teacher", role="teacher")
        self.create_user("student")
        with self.app.app_context():
            teacher_id = db.session.scalar(
                db.select(User.id).where(User.username == "teacher")
            )
        course_id = self.create_course(teacher_id)
        with self.app.app_context():
            course = db.session.get(Course, course_id)
            lesson = Lesson(course=course, title="Lesson 1", content="Content", position=1)
            db.session.add(lesson)
            db.session.commit()
            lesson_id = lesson.id

        self.login("student")
        token = self.csrf_token()
        response = self.client.post(
            f"/api/courses/{course_id}/enroll", headers={"X-CSRFToken": token}
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json["enrolled"])
        response = self.client.post(
            f"/api/courses/{course_id}/lessons/{lesson_id}/complete",
            headers={"X-CSRFToken": token},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["progress_percent"], 100)
        self.client.post(
            f"/api/courses/{course_id}/lessons/{lesson_id}/complete",
            headers={"X-CSRFToken": token},
        )
        with self.app.app_context():
            self.assertEqual(
                db.session.scalar(db.select(db.func.count(Enrollment.id))), 1
            )
            self.assertEqual(
                db.session.scalar(db.select(db.func.count(LessonProgress.id))), 1
            )

    def test_api_requires_csrf_and_course_enrollment(self):
        self.create_user("teacher", role="teacher")
        self.create_user("student")
        with self.app.app_context():
            teacher_id = db.session.scalar(
                db.select(User.id).where(User.username == "teacher")
            )
        course_id = self.create_course(teacher_id)
        with self.app.app_context():
            lesson = Lesson(
                course_id=course_id, title="Lesson 1", content="Content", position=1
            )
            db.session.add(lesson)
            db.session.commit()
            lesson_id = lesson.id

        self.login("student")
        response = self.client.post(
            f"/api/courses/{course_id}/lessons/{lesson_id}/complete"
        )
        self.assertEqual(response.status_code, 400)
        response = self.client.post(
            f"/api/courses/{course_id}/lessons/{lesson_id}/complete",
            headers={"X-CSRFToken": self.csrf_token()},
        )
        self.assertEqual(response.status_code, 403)

    def test_review_is_one_per_course_and_html_is_sanitized(self):
        self.create_user("teacher", role="teacher")
        self.create_user("student")
        with self.app.app_context():
            teacher_id = db.session.scalar(
                db.select(User.id).where(User.username == "teacher")
            )
            student_id = db.session.scalar(
                db.select(User.id).where(User.username == "student")
            )
        course_id = self.create_course(teacher_id)
        with self.app.app_context():
            db.session.add(Enrollment(user_id=student_id, course_id=course_id))
            db.session.commit()

        self.login("student")
        response = self.client.post(
            f"/courses/{course_id}/reviews",
            data={
                "rating": "5",
                "text": "<p>Great!</p><script>alert(1)</script>",
            },
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Great!", response.data)
        self.assertNotIn(b"alert(1)", response.data)
        self.client.post(
            f"/courses/{course_id}/reviews",
            data={"rating": "4", "text": "Updated review"},
        )
        with self.app.app_context():
            reviews = db.session.scalars(
                db.select(Review).where(Review.course_id == course_id)
            ).all()
            self.assertEqual(len(reviews), 1)
            self.assertEqual(reviews[0].rating, 4)

    def test_api_review_requires_enrollment_and_sanitizes_html(self):
        self.create_user("teacher", role="teacher")
        self.create_user("student")
        with self.app.app_context():
            teacher_id = db.session.scalar(
                db.select(User.id).where(User.username == "teacher")
            )
            student_id = db.session.scalar(
                db.select(User.id).where(User.username == "student")
            )
        course_id = self.create_course(teacher_id)
        self.login("student")
        token = self.csrf_token()
        response = self.client.post(
            f"/api/courses/{course_id}/reviews",
            json={"rating": 5, "text": "Good"},
            headers={"X-CSRFToken": token},
        )
        self.assertEqual(response.status_code, 403)

        with self.app.app_context():
            db.session.add(Enrollment(user_id=student_id, course_id=course_id))
            db.session.commit()
        response = self.client.post(
            f"/api/courses/{course_id}/reviews",
            json={"rating": 5, "text": "<script>alert(1)</script><p>Good</p>"},
            headers={"X-CSRFToken": token},
        )
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("<script>", response.json["text"])
        self.assertEqual(response.json["text"], "<p>Good</p>")
        invalid_response = self.client.post(
            f"/api/courses/{course_id}/reviews",
            json={"rating": 6, "text": "Invalid rating"},
            headers={"X-CSRFToken": token},
        )
        self.assertEqual(invalid_response.status_code, 422)

    def test_catalog_api_and_swagger_spec(self):
        teacher_id = self.create_user("teacher", role="teacher")
        course_id = self.create_course(teacher_id)
        response = self.client.get("/api/courses")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json[0]["id"], course_id)
        response = self.client.get(f"/api/courses/{course_id}")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["title"], "Flask Basics")
        response = self.client.get("/api/openapi.json")
        self.assertEqual(response.status_code, 200)
        self.assertIn("openapi", response.json)
        completion_operation = response.json["paths"][
            "/api/courses/{course_id}/lessons/{lesson_id}/complete"
        ]["post"]
        self.assertIn(
            "X-CSRFToken",
            [parameter["name"] for parameter in completion_operation["parameters"]],
        )
        response = self.client.get("/api/swagger-ui")
        self.assertIn(response.status_code, (200, 308))

    def test_lesson_content_requires_enrollment(self):
        teacher_id = self.create_user("teacher", role="teacher")
        student_id = self.create_user("student")
        course_id = self.create_course(teacher_id)
        with self.app.app_context():
            lesson = Lesson(
                course_id=course_id,
                title="Members-only lesson",
                content="Private lesson material",
                position=1,
            )
            db.session.add(lesson)
            db.session.commit()
            lesson_id = lesson.id

        response = self.client.get(
            f"/courses/{course_id}/lessons/{lesson_id}"
        )
        self.assertEqual(response.status_code, 302)
        self.login("student")
        response = self.client.get(f"/courses/{course_id}")
        self.assertNotIn(b"Private lesson material", response.data)
        response = self.client.get(
            f"/courses/{course_id}/lessons/{lesson_id}"
        )
        self.assertEqual(response.status_code, 403)
        with self.app.app_context():
            db.session.add(Enrollment(user_id=student_id, course_id=course_id))
            db.session.commit()
        response = self.client.get(
            f"/courses/{course_id}/lessons/{lesson_id}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Private lesson material", response.data)

    def test_course_description_is_sanitized_and_ckeditor_renders(self):
        teacher_id = self.create_user("teacher", role="teacher")
        self.login("teacher")
        response = self.client.post(
            "/courses/new",
            data={
                "title": "Safe HTML",
                "description": "<p>Welcome</p><script>alert(1)</script>",
                "category_name": "",
                "is_published": "y",
            },
        )
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            course = db.session.scalar(
                db.select(Course).where(Course.teacher_id == teacher_id)
            )
            self.assertEqual(course.description, "<p>Welcome</p>")
        page = self.client.get("/courses/new")
        self.assertIn(b"ckeditor", page.data.lower())

    def test_course_image_validation_and_serving(self):
        teacher_id = self.create_user("teacher", role="teacher")
        self.login("teacher")
        image_buffer = io.BytesIO()
        Image.new("RGB", (4, 4), color="blue").save(image_buffer, format="PNG")
        image_bytes = image_buffer.getvalue()
        response = self.client.post(
            "/courses/new",
            data={
                "title": "Image Course",
                "description": "Course description",
                "category_name": "",
                "is_published": "y",
                "image": (io.BytesIO(image_bytes), "course.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 302)
        with self.app.app_context():
            course = db.session.scalar(
                db.select(Course).where(Course.teacher_id == teacher_id)
            )
            image_name = course.image
            self.assertTrue(Path(self.upload_dir.name, image_name).is_file())
        catalog = self.client.get("/courses")
        self.assertIn(
            f'src="/courses/uploads/{image_name}"'.encode(),
            catalog.data,
        )
        response = self.client.get(f"/courses/uploads/{image_name}")
        self.assertEqual(response.status_code, 200)
        response.close()
        response = self.client.post(
            "/courses/new",
            data={
                "title": "Invalid Image",
                "description": "Course description",
                "category_name": "",
                "image": (io.BytesIO(b"not an image"), "fake.jpg"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)
        with self.app.app_context():
            self.assertEqual(
                db.session.scalar(
                    db.select(db.func.count(Course.id)).where(
                        Course.title == "Invalid Image"
                    )
                ),
                0,
            )

        self.app.config["MAX_COURSE_IMAGE_SIZE"] = 10
        image_buffer.seek(0)
        response = self.client.post(
            "/courses/new",
            data={
                "title": "Oversized Image",
                "description": "Course description",
                "category_name": "",
                "image": (io.BytesIO(image_bytes), "large.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(response.status_code, 200)


if __name__ == "__main__":
    unittest.main()
