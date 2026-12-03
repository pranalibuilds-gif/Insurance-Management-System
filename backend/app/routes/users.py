from uuid import UUID

from flask import Blueprint, jsonify, request
from marshmallow import Schema, ValidationError, fields, validate

from app.models.enums import UserRole
from app.schemas.user_schema import (
    CreateStaffUserSchema,
    UpdateUserStatusSchema,
    UserResponseSchema,
)
from app.services.user_service import UserService
from app.utils.decorators import get_current_user, role_required
from app.utils.errors import BadRequestError
from app.utils.schema_validation import load_payload

users_bp = Blueprint("users", __name__, url_prefix="/api/v1/users")


class _UserListQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(
        load_default=20, validate=validate.Range(min=1, max=100)
    )
    role = fields.String(
        load_default=None, allow_none=True, validate=validate.OneOf(
            [role.value for role in UserRole]
        )
    )


def _query_payload():
    try:
        return _UserListQuerySchema().load(request.args)
    except ValidationError as error:
        raise BadRequestError("Invalid user-list query parameters.", error.messages) from error


@users_bp.get("")
@role_required(UserRole.ADMIN)
def list_users():
    actor = get_current_user()
    query = _query_payload()
    users, meta = UserService.list_users(
        actor,
        page=query["page"],
        per_page=query["per_page"],
        role=query["role"],
    )
    return jsonify(
        {"data": UserResponseSchema(many=True).dump(users), "meta": meta}
    ), 200


@users_bp.post("")
@role_required(UserRole.ADMIN)
def create_staff_user():
    actor = get_current_user()
    payload = load_payload(CreateStaffUserSchema(), request.get_json())
    user = UserService.create_staff_user(payload, actor)
    return jsonify({"data": UserResponseSchema().dump(user)}), 201


@users_bp.patch("/<uuid:user_id>/status")
@role_required(UserRole.ADMIN)
def update_user_status(user_id: UUID):
    actor = get_current_user()
    payload = load_payload(UpdateUserStatusSchema(), request.get_json())
    user = UserService.set_active(user_id, payload["is_active"], actor)
    return jsonify({"data": UserResponseSchema().dump(user)}), 200
