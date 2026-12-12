import re
import unittest

from app import bcrypt, create_app, db
from app.courses.models import Course, Lesson
from app.users.models import User


class CoursesTestCase(unittest.TestCase):
    def setUp(self):
        self.app = create_app("testing")
        self.client = self.app.test_client()
        with self.app.app_context():
            db.create_all()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.drop_all()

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
            from app.products.models import Category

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
        page = self.client.get("/users/login")
        token = re.search(
            rb'name="csrf_token"[^>]*value="([^"]+)"', page.data
        ).group(1).decode()
        response = self.client.post(
            "/users/logout", data={"csrf_token": token}
        )
        self.assertEqual(response.status_code, 302)


if __name__ == "__main__":
    unittest.main()
