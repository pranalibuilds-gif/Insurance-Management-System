from marshmallow import Schema, fields, validate


class DashboardQuerySchema(Schema):
    months = fields.Integer(
        load_default=6, validate=validate.Range(min=1, max=24)
    )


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
