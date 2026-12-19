from uuid import UUID

from flask import Blueprint, jsonify, request
from marshmallow import ValidationError

from app.models.enums import UserRole
from app.schemas.product_schema import (
    PolicyProductCreateSchema,
    PolicyProductListQuerySchema,
    PolicyProductResponseSchema,
    PolicyProductUpdateSchema,
    PolicyProductVersionResponseSchema,
)
from app.services.product_service import ProductService
from app.utils.decorators import get_current_user, role_required
from app.utils.errors import BadRequestError
from app.utils.schema_validation import load_payload

products_bp = Blueprint("products", __name__, url_prefix="/api/v1/products")


def _query_payload():
    try:
        return PolicyProductListQuerySchema().load(request.args)
    except ValidationError as error:
        raise BadRequestError(
            "Invalid product-list query parameters.", error.messages
        ) from error


@products_bp.get("")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def list_products():
    result = ProductService.list_products(_query_payload(), get_current_user())
    return jsonify(
        {
            "data": PolicyProductResponseSchema(many=True).dump(result.items),
            "meta": {
                "total": result.total,
                "page": result.page,
                "per_page": result.per_page,
                "pages": result.pages,
            },
        }
    ), 200


@products_bp.post("")
@role_required(UserRole.ADMIN)
def create_product():
    payload = load_payload(PolicyProductCreateSchema(), request.get_json())
    product = ProductService.create_product(payload, get_current_user())
    return jsonify({"data": PolicyProductResponseSchema().dump(product)}), 201


@products_bp.get("/<uuid:product_id>")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def get_product(product_id: UUID):
    product = ProductService.get_product(product_id, get_current_user())
    return jsonify({"data": PolicyProductResponseSchema().dump(product)}), 200


@products_bp.get("/<uuid:product_id>/versions")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def list_product_versions(product_id: UUID):
    versions = ProductService.list_product_versions(
        product_id, get_current_user()
    )
    return jsonify(
        {"data": PolicyProductVersionResponseSchema(many=True).dump(versions)}
    ), 200


@products_bp.patch("/<uuid:product_id>")
@role_required(UserRole.ADMIN)
def update_product(product_id: UUID):
    payload = load_payload(PolicyProductUpdateSchema(), request.get_json())
    product = ProductService.update_product(
        product_id, payload, get_current_user()
    )
    return jsonify({"data": PolicyProductResponseSchema().dump(product)}), 200
