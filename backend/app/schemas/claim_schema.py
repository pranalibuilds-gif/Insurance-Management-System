from decimal import Decimal

from marshmallow import (
    Schema,
    ValidationError,
    fields,
    pre_load,
    validate,
    validates,
)

from app.models.enums import (
    ClaimAssignmentStatus,
    ClaimReviewStatus,
)
from app.schemas.product_schema import validate_currency

_MAX_NUMERIC_12_2 = Decimal("10000000000.00")


def validate_approved_amount(value: Decimal) -> None:
    if value < 0:
        raise ValidationError("Amount cannot be negative.")
    if value >= _MAX_NUMERIC_12_2:
        raise ValidationError("Amount exceeds the Numeric(12, 2) limit.")
    if value.as_tuple().exponent < -2:
        raise ValidationError("Amount may have at most two decimal places.")


class ClaimSubmitSchema(Schema):
    policy_id = fields.UUID(required=True)
    incident_at = fields.DateTime(required=True, format="iso")
    claimed_amount = fields.Decimal(
        required=True, as_string=True, validate=validate_currency
    )
    reason = fields.String(required=True, validate=validate.Length(min=1))

    @validates("incident_at")
    def require_timezone(self, value, **kwargs):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValidationError("incident_at must include a UTC offset.")

    @pre_load
    def normalize_reason(self, data, **kwargs):
        if isinstance(data, dict) and isinstance(data.get("reason"), str):
            normalized = dict(data)
            normalized["reason"] = normalized["reason"].strip()
            return normalized
        return data


class ClaimReassignSchema(Schema):
    assigned_agent_id = fields.UUID(required=True)


class ClaimAdjudicateSchema(Schema):
    review_status = fields.String(
        required=True,
        validate=validate.OneOf(
            [
                ClaimReviewStatus.UNDER_REVIEW.value,
                ClaimReviewStatus.APPROVED.value,
                ClaimReviewStatus.PARTIALLY_APPROVED.value,
                ClaimReviewStatus.REJECTED.value,
            ]
        ),
    )
    approved_amount = fields.Decimal(
        required=False,
        allow_none=True,
        as_string=True,
        validate=validate_approved_amount,
    )
    reviewer_remarks = fields.String(required=False, allow_none=True)

    @pre_load
    def normalize_fields(self, data, **kwargs):
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        if isinstance(normalized.get("review_status"), str):
            normalized["review_status"] = normalized["review_status"].strip().upper()
        if isinstance(normalized.get("reviewer_remarks"), str):
            normalized["reviewer_remarks"] = normalized[
                "reviewer_remarks"
            ].strip()
        return normalized


class ClaimListQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(
        load_default=20, validate=validate.Range(min=1, max=100)
    )
    assignment_status = fields.String(
        load_default=None,
        allow_none=True,
        validate=validate.OneOf(
            [status.value for status in ClaimAssignmentStatus]
        ),
    )
    review_status = fields.String(
        load_default=None,
        allow_none=True,
        validate=validate.OneOf([status.value for status in ClaimReviewStatus]),
    )
    assigned_agent_id = fields.UUID(load_default=None, allow_none=True)
    policy_id = fields.UUID(load_default=None, allow_none=True)

    @pre_load
    def normalize_statuses(self, data, **kwargs):
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        for field_name in ("assignment_status", "review_status"):
            if isinstance(normalized.get(field_name), str):
                normalized[field_name] = normalized[field_name].strip().upper()
        return normalized


class CustomerClaimDetailsSchema(Schema):
    id = fields.UUID(dump_only=True)
    name = fields.String(dump_only=True)
    email = fields.Email(dump_only=True)
    dob = fields.Date(dump_only=True, allow_none=True)
    phone = fields.String(dump_only=True, allow_none=True)
    address = fields.String(dump_only=True, allow_none=True)
    kyc_status = fields.Function(
        lambda customer: customer.kyc_status.value, dump_only=True
    )
    assigned_agent_id = fields.UUID(dump_only=True, allow_none=True)


class ReassignedCustomerDetailsSchema(Schema):
    id = fields.UUID(dump_only=True)
    name = fields.String(dump_only=True)
    email = fields.Email(dump_only=True)
    phone = fields.String(dump_only=True, allow_none=True)


class ClaimPolicySummarySchema(Schema):
    id = fields.UUID(dump_only=True)
    policy_number = fields.String(dump_only=True)
    policy_type = fields.Function(
        lambda policy: policy.policy_type.value, dump_only=True
    )
    status = fields.Function(lambda policy: policy.status.value, dump_only=True)
    effective_status = fields.Function(
        lambda policy: policy.effective_status, dump_only=True
    )
    coverage_amount = fields.Decimal(as_string=True, dump_only=True)
    remaining_coverage = fields.String(dump_only=True)
    start_date = fields.DateTime(dump_only=True, allow_none=True)
    end_date = fields.DateTime(dump_only=True, allow_none=True)
    cancelled_at = fields.DateTime(dump_only=True, allow_none=True)


class ClaimResponseFieldsSchema(Schema):
    id = fields.UUID(dump_only=True)
    claim_number = fields.String(dump_only=True)
    policy_id = fields.UUID(dump_only=True)
    policy = fields.Nested(ClaimPolicySummarySchema, dump_only=True)
    incident_at = fields.DateTime(dump_only=True)
    claimed_amount = fields.Decimal(as_string=True, dump_only=True)
    approved_amount = fields.Decimal(
        as_string=True, dump_only=True, allow_none=True
    )
    reason = fields.String(dump_only=True)
    assignment_status = fields.Function(
        lambda claim: claim.assignment_status.value, dump_only=True
    )
    assigned_agent_id = fields.UUID(dump_only=True, allow_none=True)
    review_status = fields.Function(
        lambda claim: claim.review_status.value, dump_only=True
    )
    reviewer_remarks = fields.String(dump_only=True, allow_none=True)
    resolved_at = fields.DateTime(dump_only=True, allow_none=True)
    created_at = fields.DateTime(dump_only=True)


class ClaimResponseSchema(ClaimResponseFieldsSchema):
    customer = fields.Nested(
        CustomerClaimDetailsSchema, dump_only=True, attribute="policy.customer"
    )


class ReassignedClaimResponseSchema(ClaimResponseFieldsSchema):
    customer = fields.Nested(
        ReassignedCustomerDetailsSchema,
        dump_only=True,
        attribute="policy.customer",
    )
