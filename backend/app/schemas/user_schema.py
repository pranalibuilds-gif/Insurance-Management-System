from marshmallow import Schema, fields, validate

from app.schemas.base_schema import EmailNormalizationSchema


class CreateStaffUserSchema(EmailNormalizationSchema):
    name = fields.String(required=True, validate=validate.Length(min=1, max=120))
    email = fields.Email(required=True, validate=validate.Length(max=255))
    password = fields.String(
        required=True, load_only=True, validate=validate.Length(min=8, max=128)
    )
    role = fields.String(
        required=True, validate=validate.OneOf(["ADMIN", "AGENT"])
    )


class UpdateUserStatusSchema(Schema):
    is_active = fields.Boolean(required=True)


class UserResponseSchema(Schema):
    id = fields.UUID(dump_only=True)
    name = fields.String(dump_only=True)
    email = fields.Email(dump_only=True)
    role = fields.Function(
        lambda user: user.role.value, dump_only=True
    )
    is_active = fields.Boolean(dump_only=True)
    created_at = fields.DateTime(dump_only=True)
