from marshmallow import Schema, fields, validate


class MockPaymentExecuteSchema(Schema):
    """Outcome is an explicit simulation control for demos; it is not a gateway."""

    outcome = fields.String(
        required=True,
        validate=validate.OneOf(["SUCCESS", "FAILED"]),
        metadata={
            "description": (
                "Demo-only mock outcome. This endpoint is not a production payment gateway."
            )
        },
    )


class PremiumPaymentResponseSchema(Schema):
    id = fields.UUID(dump_only=True)
    policy_id = fields.UUID(dump_only=True)
    transaction_ref = fields.String(dump_only=True)
    amount = fields.Decimal(as_string=True, dump_only=True)
    payment_status = fields.Function(
        lambda payment: payment.payment_status.value, dump_only=True
    )
    payment_date = fields.DateTime(dump_only=True)
    initiated_by_user_id = fields.UUID(dump_only=True)
    created_at = fields.DateTime(dump_only=True)


class PaymentReceiptSchema(Schema):
    transaction_ref = fields.String(dump_only=True)
    amount = fields.Decimal(as_string=True, dump_only=True)
    currency = fields.String(dump_only=True)
    payment_date = fields.DateTime(dump_only=True)
    policy_number = fields.String(dump_only=True)
    policy_type = fields.String(dump_only=True)
    customer_name = fields.String(dump_only=True)
    customer_email = fields.Email(dump_only=True)


class PaymentListQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(
        load_default=20, validate=validate.Range(min=1, max=100)
    )
