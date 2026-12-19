from uuid import UUID

from flask import Blueprint, jsonify, request, send_file
from marshmallow import ValidationError

from app.models.enums import UserRole
from app.schemas.payment_schema import (
    MockPaymentExecuteSchema,
    PaymentListQuerySchema,
    PaymentReceiptSchema,
    PremiumPaymentResponseSchema,
)
from app.services.payment_service import PaymentService
from app.services.pdf_service import generate_payment_receipt_pdf
from app.utils.decorators import get_current_user, role_required
from app.utils.errors import BadRequestError
from app.utils.schema_validation import load_payload

payments_bp = Blueprint("payments", __name__, url_prefix="/api/v1/payments")


def _query_payload() -> dict:
    try:
        return PaymentListQuerySchema().load(request.args)
    except ValidationError as error:
        raise BadRequestError(
            "Invalid payment-list query parameters.", error.messages
        ) from error


@payments_bp.post("/policies/<uuid:policy_id>/execute")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def execute_mock_payment(policy_id: UUID):
    payload = load_payload(MockPaymentExecuteSchema(), request.get_json())
    payment = PaymentService.execute_mock_payment(
        policy_id, payload["outcome"], get_current_user()
    )
    return jsonify(
        {"data": PremiumPaymentResponseSchema().dump(payment)}
    ), 201


@payments_bp.get("/policies/<uuid:policy_id>")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def list_policy_payments(policy_id: UUID):
    query = _query_payload()
    result = PaymentService.list_policy_payments(
        policy_id, query["page"], query["per_page"], get_current_user()
    )
    return jsonify(
        {
            "data": PremiumPaymentResponseSchema(many=True).dump(result.items),
            "meta": {
                "total": result.total,
                "page": result.page,
                "per_page": result.per_page,
                "pages": result.pages,
            },
        }
    ), 200


@payments_bp.get("/<uuid:payment_id>/receipt")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def get_payment_receipt(payment_id: UUID):
    receipt = PaymentService.get_receipt(payment_id, get_current_user())
    return jsonify({"data": PaymentReceiptSchema().dump(receipt)}), 200


@payments_bp.get("/<uuid:payment_id>/receipt.pdf")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def download_payment_receipt(payment_id: UUID):
    payment, policy, customer = PaymentService.get_receipt_records(
        payment_id, get_current_user()
    )
    pdf = generate_payment_receipt_pdf(payment, policy, customer)
    return send_file(
        pdf,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{payment.transaction_ref}-receipt.pdf",
    )
