from marshmallow import fields, validate

from app.schemas.base_schema import EmailNormalizationSchema


class RegisterSchema(EmailNormalizationSchema):
    name = fields.String(required=True, validate=validate.Length(min=1, max=120))
    email = fields.Email(required=True, validate=validate.Length(max=255))
    password = fields.String(required=True, validate=validate.Length(min=8, max=128))
    dob = fields.Date(required=False, allow_none=True)
    phone = fields.String(required=False, allow_none=True, validate=validate.Length(max=32))
    address = fields.String(required=False, allow_none=True)


class LoginSchema(EmailNormalizationSchema):
    email = fields.Email(required=True, validate=validate.Length(max=255))
    password = fields.String(required=True, load_only=True, validate=validate.Length(min=1))


class ActivateCustomerSchema(EmailNormalizationSchema):
    email = fields.Email(required=True, validate=validate.Length(max=255))
    activation_code = fields.String(
        required=True, load_only=True, validate=validate.Length(min=1, max=256)
    )
    password = fields.String(required=True, load_only=True, validate=validate.Length(min=8, max=128))
