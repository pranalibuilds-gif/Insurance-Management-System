from uuid import UUID

from flask import Blueprint, jsonify, request
from marshmallow import ValidationError

from app.models.enums import UserRole
from app.schemas.customer_schema import (
    CustomerCreateSchema,
    CustomerListQuerySchema,
    CustomerResponseSchema,
    CustomerUpdateSchema,
)
from app.services.customer_service import CustomerService
from app.utils.decorators import get_current_user, role_required
from app.utils.errors import BadRequestError
from app.utils.schema_validation import load_payload

customers_bp = Blueprint("customers", __name__, url_prefix="/api/v1/customers")


def _query_payload():
    try:
        return CustomerListQuerySchema().load(request.args)
    except ValidationError as error:
        raise BadRequestError(
            "Invalid customer-list query parameters.", error.messages
        ) from error


def _customer_response(customer):
    return CustomerResponseSchema().dump(customer)


@customers_bp.get("/me")
@role_required(UserRole.CUSTOMER)
def get_my_profile():
    customer = CustomerService.get_my_customer_profile(get_current_user())
    return jsonify({"data": _customer_response(customer)}), 200


@customers_bp.get("")
@role_required(UserRole.ADMIN, UserRole.AGENT)
def list_customers():
    result = CustomerService.list_customers(
        _query_payload(), get_current_user()
    )
    return jsonify(
        {
            "data": CustomerResponseSchema(many=True).dump(result.items),
            "meta": {
                "total": result.total,
                "page": result.page,
                "per_page": result.per_page,
                "pages": result.pages,
            },
        }
    ), 200


@customers_bp.post("")
@role_required(UserRole.ADMIN, UserRole.AGENT)
def create_customer():
    payload = load_payload(CustomerCreateSchema(), request.get_json())
    customer, activation_code = CustomerService.create_customer(
        payload, get_current_user()
    )
    return jsonify(
        {
            "data": {
                "customer": _customer_response(customer),
                "activation_code": activation_code,
            }
        }
    ), 201


@customers_bp.get("/<uuid:customer_id>")
@role_required(UserRole.ADMIN, UserRole.AGENT)
def get_customer(customer_id: UUID):
    customer = CustomerService.get_customer(customer_id, get_current_user())
    return jsonify({"data": _customer_response(customer)}), 200


@customers_bp.patch("/<uuid:customer_id>")
@role_required(UserRole.ADMIN, UserRole.AGENT)
def update_customer(customer_id: UUID):
    payload = load_payload(CustomerUpdateSchema(), request.get_json())
    customer = CustomerService.update_customer(
        customer_id, payload, get_current_user()
    )
    return jsonify({"data": _customer_response(customer)}), 200


@customers_bp.post("/<uuid:customer_id>/activation-code")
@role_required(UserRole.ADMIN, UserRole.AGENT)
def regenerate_activation_code(customer_id: UUID):
    customer, activation_code = CustomerService.regenerate_activation_code(
        customer_id, get_current_user()
    )
    return jsonify(
        {
            "data": {
                "customer": _customer_response(customer),
                "activation_code": activation_code,
            }
        }
    ), 200
