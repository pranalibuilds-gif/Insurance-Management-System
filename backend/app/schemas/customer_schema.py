from marshmallow import (
    Schema,
    ValidationError,
    fields,
    pre_load,
    validates_schema,
    validate,
)

from app.models.enums import KycStatus
from app.schemas.base_schema import EmailNormalizationSchema


class CustomerCreateSchema(EmailNormalizationSchema):
    name = fields.String(required=True, validate=validate.Length(min=1, max=160))
    email = fields.Email(required=True, validate=validate.Length(max=255))
    dob = fields.Date(required=False, allow_none=True)
    phone = fields.String(required=False, allow_none=True, validate=validate.Length(max=32))
    address = fields.String(required=False, allow_none=True)
    assigned_agent_id = fields.UUID(required=False, allow_none=True)


class CustomerUpdateSchema(Schema):
    name = fields.String(required=False, validate=validate.Length(min=1, max=160))
    dob = fields.Date(required=False, allow_none=True)
    phone = fields.String(required=False, allow_none=True, validate=validate.Length(max=32))
    address = fields.String(required=False, allow_none=True)
    assigned_agent_id = fields.UUID(required=False, allow_none=True)
    kyc_status = fields.String(
        required=False,
        validate=validate.OneOf([status.value for status in KycStatus]),
    )

    @pre_load
    def normalize_name(self, data, **kwargs):
        if isinstance(data, dict) and isinstance(data.get("name"), str):
            data = dict(data)
            data["name"] = data["name"].strip()
        return data

    @validates_schema
    def require_update_fields(self, data, **kwargs):
        if not data:
            raise ValidationError("At least one field must be provided.")


class CustomerListQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(
        load_default=20, validate=validate.Range(min=1, max=100)
    )
    search = fields.String(load_default=None, allow_none=True)
    kyc_status = fields.String(
        load_default=None,
        allow_none=True,
        validate=validate.OneOf([status.value for status in KycStatus]),
    )
    assigned_agent_id = fields.UUID(load_default=None, allow_none=True)


class CustomerResponseSchema(Schema):
    id = fields.UUID(dump_only=True)
    user_id = fields.UUID(dump_only=True, allow_none=True)
    assigned_agent_id = fields.UUID(dump_only=True, allow_none=True)
    name = fields.String(dump_only=True)
    email = fields.Email(dump_only=True)
    dob = fields.Date(dump_only=True, allow_none=True)
    phone = fields.String(dump_only=True, allow_none=True)
    address = fields.String(dump_only=True, allow_none=True)
    kyc_status = fields.Function(
        lambda customer: customer.kyc_status.value, dump_only=True
    )
    created_at = fields.DateTime(dump_only=True)
