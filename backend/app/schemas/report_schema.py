from datetime import datetime, timedelta, timezone

from marshmallow import (
    Schema,
    ValidationError,
    fields,
    pre_load,
    validate,
    validates_schema,
)

from app.models.enums import PaymentStatus


class DashboardQuerySchema(Schema):
    months = fields.Integer(
        load_default=6, validate=validate.Range(min=1, max=24)
    )


class CSVExportQuerySchema(Schema):
    from_date = fields.Date(required=False)
    to_date = fields.Date(required=False)
    payment_status = fields.String(
        required=False,
        validate=validate.OneOf(
            [PaymentStatus.PAID.value, PaymentStatus.FAILED.value]
        ),
    )

    @pre_load
    def apply_default_date_window(self, data, **kwargs):
        del kwargs
        if not isinstance(data, dict):
            return data
        today = datetime.now(timezone.utc).date()
        normalized = dict(data)
        normalized.setdefault(
            "from_date", (today - timedelta(days=30)).isoformat()
        )
        normalized.setdefault("to_date", today.isoformat())
        return normalized

    @validates_schema
    def validate_date_window(self, data, **kwargs):
        del kwargs
        from_date = data.get("from_date")
        to_date = data.get("to_date")
        if from_date is not None and to_date is not None:
            if from_date > to_date:
                raise ValidationError(
                    {"to_date": ["to_date must be on or after from_date."]}
                )
            if (to_date - from_date).days > 366:
                raise ValidationError(
                    {"to_date": ["The export date range cannot exceed 366 days."]}
                )


def sanitize_csv_cell(value):
    if not isinstance(value, str):
        return value
    if value.startswith(("\t", "\r")) or value.lstrip()[:1] in (
        "=",
        "+",
        "-",
        "@",
        "\t",
        "\r",
    ):
        return f"'{value}"
    return value


class MonthlyCashCollectionSchema(Schema):
    month = fields.String(dump_only=True)
    collected_amount = fields.String(dump_only=True)
    payment_count = fields.Integer(dump_only=True)


class ClaimOutcomeSchema(Schema):
    status = fields.String(dump_only=True)
    count = fields.Integer(dump_only=True)
    claimed_amount = fields.String(dump_only=True)
    approved_amount = fields.String(dump_only=True)


class DashboardSummarySchema(Schema):
    total_customers = fields.Integer(dump_only=True)
    policies_by_status = fields.Dict(
        keys=fields.String(), values=fields.Integer(), dump_only=True
    )
    total_cash_collected_inr = fields.String(dump_only=True)
    total_claimed_inr = fields.String(dump_only=True)
    total_approved_payout_inr = fields.String(dump_only=True)
    claim_payout_ratio_percent = fields.String(dump_only=True)
    open_claims_count = fields.Integer(dump_only=True)
    monthly_cash_collections = fields.List(
        fields.Nested(MonthlyCashCollectionSchema), dump_only=True
    )
    claim_outcomes = fields.List(
        fields.Nested(ClaimOutcomeSchema), dump_only=True
    )
