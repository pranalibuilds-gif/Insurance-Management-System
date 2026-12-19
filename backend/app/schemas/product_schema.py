from decimal import Decimal

from marshmallow import (
    Schema,
    ValidationError,
    fields,
    pre_load,
    validate,
    validates_schema,
)

from app.models.enums import PolicyType

_MAX_NUMERIC_12_2 = Decimal("10000000000.00")


def validate_currency(value: Decimal) -> None:
    if value <= 0:
        raise ValidationError("Amount must be greater than zero.")
    if value >= _MAX_NUMERIC_12_2:
        raise ValidationError("Amount exceeds the Numeric(12, 2) limit.")
    if value.as_tuple().exponent < -2:
        raise ValidationError("Amount may have at most two decimal places.")


class _ProductInputSchema(Schema):
    code = fields.String(
        required=True, validate=validate.Length(min=1, max=32)
    )
    name = fields.String(
        required=True, validate=validate.Length(min=1, max=160)
    )
    policy_type = fields.String(
        required=True,
        validate=validate.OneOf([policy_type.value for policy_type in PolicyType]),
    )
    description = fields.String(required=False, allow_none=True)
    coverage_amount = fields.Decimal(
        required=True, as_string=True, validate=validate_currency
    )
    base_premium = fields.Decimal(
        required=True, as_string=True, validate=validate_currency
    )
    duration_days = fields.Integer(required=True, validate=validate.Range(min=1))
    is_active = fields.Boolean(load_default=True)

    @pre_load
    def normalize_text_fields(self, data, **kwargs):
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        if isinstance(normalized.get("code"), str):
            normalized["code"] = normalized["code"].strip().upper()
        if isinstance(normalized.get("name"), str):
            normalized["name"] = normalized["name"].strip()
        if isinstance(normalized.get("policy_type"), str):
            normalized["policy_type"] = normalized["policy_type"].strip().upper()
        return normalized


class PolicyProductCreateSchema(_ProductInputSchema):
    pass


class PolicyProductUpdateSchema(Schema):
    code = fields.String(required=False, validate=validate.Length(min=1, max=32))
    name = fields.String(required=False, validate=validate.Length(min=1, max=160))
    policy_type = fields.String(
        required=False,
        validate=validate.OneOf([policy_type.value for policy_type in PolicyType]),
    )
    description = fields.String(required=False, allow_none=True)
    coverage_amount = fields.Decimal(
        required=False, as_string=True, validate=validate_currency
    )
    base_premium = fields.Decimal(
        required=False, as_string=True, validate=validate_currency
    )
    duration_days = fields.Integer(required=False, validate=validate.Range(min=1))
    is_active = fields.Boolean(required=False)

    @pre_load
    def normalize_text_fields(self, data, **kwargs):
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        if isinstance(normalized.get("code"), str):
            normalized["code"] = normalized["code"].strip().upper()
        if isinstance(normalized.get("name"), str):
            normalized["name"] = normalized["name"].strip()
        if isinstance(normalized.get("policy_type"), str):
            normalized["policy_type"] = normalized["policy_type"].strip().upper()
        return normalized

    @validates_schema
    def require_update_fields(self, data, **kwargs):
        if not data:
            raise ValidationError("At least one field must be provided.")


class PolicyProductListQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(
        load_default=20, validate=validate.Range(min=1, max=100)
    )
    policy_type = fields.String(
        load_default=None,
        allow_none=True,
        validate=validate.OneOf([policy_type.value for policy_type in PolicyType]),
    )
    is_active = fields.Boolean(load_default=None, allow_none=True)


class PolicyProductResponseSchema(Schema):
    id = fields.UUID(dump_only=True)
    code = fields.String(dump_only=True)
    name = fields.String(dump_only=True)
    policy_type = fields.Function(
        lambda product: product.policy_type.value, dump_only=True
    )
    description = fields.String(dump_only=True, allow_none=True)
    coverage_amount = fields.Decimal(as_string=True, dump_only=True)
    base_premium = fields.Decimal(as_string=True, dump_only=True)
    duration_days = fields.Integer(dump_only=True)
    is_active = fields.Boolean(dump_only=True)
    created_at = fields.DateTime(dump_only=True)


class PolicyProductVersionResponseSchema(Schema):
    id = fields.UUID(dump_only=True)
    product_id = fields.UUID(dump_only=True)
    version_number = fields.Integer(dump_only=True)
    policy_type = fields.Function(
        lambda version: version.policy_type.value, dump_only=True
    )
    coverage_amount = fields.Decimal(as_string=True, dump_only=True)
    base_premium = fields.Decimal(as_string=True, dump_only=True)
    duration_days = fields.Integer(dump_only=True)
    is_current = fields.Boolean(dump_only=True)
    created_by_user_id = fields.UUID(dump_only=True, allow_none=True)
    created_at = fields.DateTime(dump_only=True)
