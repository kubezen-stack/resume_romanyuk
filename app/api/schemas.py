from marshmallow import Schema, fields, validate


class CourseSummarySchema(Schema):
    id = fields.Int(dump_only=True)
    title = fields.Str()
    description = fields.Str()
    teacher_id = fields.Int()
    category_id = fields.Int(allow_none=True)
    is_published = fields.Bool()
    created_at = fields.DateTime()


class CourseDetailSchema(CourseSummarySchema):
    lessons = fields.List(
        fields.Nested(
            Schema.from_dict(
                {
                    "id": fields.Int(),
                    "title": fields.Str(),
                    "position": fields.Int(),
                }
            )
        )
    )


class EnrollmentSchema(Schema):
    course_id = fields.Int()
    enrolled = fields.Bool()


class ProgressSchema(Schema):
    lesson_id = fields.Int()
    completed = fields.Bool()
    progress_percent = fields.Int()


class ReviewInputSchema(Schema):
    rating = fields.Int(required=True, strict=True, validate=validate.Range(min=1, max=5))
    text = fields.Str(required=True, validate=validate.Length(max=5000))


class ReviewSchema(Schema):
    id = fields.Int()
    course_id = fields.Int()
    user_id = fields.Int()
    rating = fields.Int()
    text = fields.Str()
