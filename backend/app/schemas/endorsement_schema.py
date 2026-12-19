from marshmallow import (
    Schema,
    ValidationError,
    fields,
    pre_load,
    validates,
    validates_schema,
    validate,
)

from app.schemas.product_schema import validate_currency


class PolicyEndorsementCreateSchema(Schema):
    new_coverage_amount = fields.Decimal(
        required=False,
        as_string=True,
        validate=validate_currency,
    )
    new_duration_days = fields.Integer(
        required=False,
        validate=validate.Range(min=1),
    )
    new_end_date = fields.DateTime(required=False, format="iso")
    reason = fields.String(
        required=True,
        validate=validate.Length(min=1, max=1000),
    )

    @pre_load
    def normalize_reason(self, data, **kwargs):
        if isinstance(data, dict) and isinstance(data.get("reason"), str):
            normalized = dict(data)
            normalized["reason"] = normalized["reason"].strip()
            return normalized
        return data

    @validates("new_end_date")
    def validate_end_date_offset(self, value, **kwargs):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValidationError("new_end_date must include a UTC offset.")

    @validates_schema
    def require_term_change(self, data, **kwargs):
        if not any(
            data.get(field) is not None
            for field in (
                "new_coverage_amount",
                "new_duration_days",
                "new_end_date",
            )
        ):
            raise ValidationError(
                "At least one new policy term must be provided."
            )
        if (
            data.get("new_duration_days") is not None
            and data.get("new_end_date") is not None
        ):
            raise ValidationError(
                "Specify new_duration_days or new_end_date, not both."
            )


class PolicyEndorsementListQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(
        load_default=20, validate=validate.Range(min=1, max=100)
    )


class PolicyEndorsementResponseSchema(Schema):
    id = fields.UUID(dump_only=True)
    endorsement_number = fields.String(dump_only=True)
    policy_id = fields.UUID(dump_only=True)
    endorsement_type = fields.String(dump_only=True)
    previous_terms = fields.Dict(dump_only=True)
    new_terms = fields.Dict(dump_only=True)
    reason = fields.String(dump_only=True)
    effective_at = fields.DateTime(dump_only=True)
    created_by_user_id = fields.UUID(dump_only=True)
    created_at = fields.DateTime(dump_only=True)
