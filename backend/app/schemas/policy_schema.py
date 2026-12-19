from decimal import Decimal

from marshmallow import (
    Schema,
    fields,
    pre_load,
    validate,
)

from app.models.enums import PolicyStatus, PolicyType
from app.schemas.product_schema import validate_currency


class PolicyIssueSchema(Schema):
    customer_id = fields.UUID(required=True)
    product_id = fields.UUID(required=True)
    coverage_amount = fields.Decimal(
        required=False, allow_none=True, as_string=True, validate=validate_currency
    )
    premium_amount = fields.Decimal(
        required=False, allow_none=True, as_string=True, validate=validate_currency
    )
    duration_days = fields.Integer(
        required=False, allow_none=True, validate=validate.Range(min=1)
    )
    override_notes = fields.String(
        required=False, allow_none=True, validate=validate.Length(max=1000)
    )


class PolicyCancelSchema(Schema):
    cancellation_reason = fields.String(
        required=True, validate=validate.Length(min=1, max=1000)
    )

    @pre_load
    def normalize_reason(self, data, **kwargs):
        if isinstance(data, dict) and isinstance(
            data.get("cancellation_reason"), str
        ):
            normalized = dict(data)
            normalized["cancellation_reason"] = normalized[
                "cancellation_reason"
            ].strip()
            return normalized
        return data


class PolicyListQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(
        load_default=20, validate=validate.Range(min=1, max=100)
    )
    effective_status = fields.String(
        load_default=None,
        allow_none=True,
        validate=validate.OneOf(
            [status.value for status in PolicyStatus] + ["EXPIRED"]
        ),
    )
    policy_type = fields.String(
        load_default=None,
        allow_none=True,
        validate=validate.OneOf([policy_type.value for policy_type in PolicyType]),
    )
    customer_id = fields.UUID(load_default=None, allow_none=True)


class PolicyResponseSchema(Schema):
    def __init__(self, *args, remaining_coverage=None, **kwargs):
        self._remaining_coverage = remaining_coverage or {}
        super().__init__(*args, **kwargs)

    id = fields.UUID(dump_only=True)
    policy_number = fields.String(dump_only=True)
    customer_id = fields.UUID(dump_only=True)
    product_id = fields.UUID(dump_only=True)
    product_version_id = fields.UUID(dump_only=True)
    product_version_number = fields.Method(
        "get_product_version_number", dump_only=True
    )
    renewed_from_policy_id = fields.UUID(dump_only=True, allow_none=True)
    policy_type = fields.Function(
        lambda policy: policy.policy_type.value, dump_only=True
    )
    coverage_amount = fields.Decimal(as_string=True, dump_only=True)
    premium_amount = fields.Decimal(as_string=True, dump_only=True)
    duration_days = fields.Integer(dump_only=True)
    override_notes = fields.String(dump_only=True, allow_none=True)
    status = fields.Function(lambda policy: policy.status.value, dump_only=True)
    effective_status = fields.Function(
        lambda policy: policy.effective_status, dump_only=True
    )
    start_date = fields.DateTime(dump_only=True, allow_none=True)
    end_date = fields.DateTime(dump_only=True, allow_none=True)
    cancelled_at = fields.DateTime(dump_only=True, allow_none=True)
    remaining_coverage = fields.Method("get_remaining_coverage", dump_only=True)
    created_at = fields.DateTime(dump_only=True)

    def get_remaining_coverage(self, policy) -> str:
        return str(self._remaining_coverage.get(policy.id, Decimal("0.00")))

    def get_product_version_number(self, policy) -> int:
        return policy.product_version.version_number
