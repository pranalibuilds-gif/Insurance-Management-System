from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required

from app.models.enums import UserRole
from app.schemas.auth_schema import (
    ActivateCustomerSchema,
    LoginSchema,
    RegisterSchema,
)
from app.schemas.user_schema import UserResponseSchema
from app.services.auth_service import (
    activate_customer,
    login_user,
    refresh_access_token,
    register_customer,
)
from app.utils.decorators import get_current_user, role_required
from app.utils.schema_validation import load_payload

auth_bp = Blueprint("auth", __name__, url_prefix="/api/v1/auth")


def _session_response(user, tokens: dict[str, str]):
    return {
        "data": {
            "user": UserResponseSchema().dump(user),
            **tokens,
        }
    }


@auth_bp.post("/register")
def register():
    payload = load_payload(RegisterSchema(), request.get_json())
    user, tokens = register_customer(payload)
    return jsonify(_session_response(user, tokens)), 201


@auth_bp.post("/login")
def login():
    payload = load_payload(LoginSchema(), request.get_json())
    user, tokens = login_user(payload["email"], payload["password"])
    return jsonify(_session_response(user, tokens)), 200


@auth_bp.post("/activate")
def activate():
    payload = load_payload(ActivateCustomerSchema(), request.get_json())
    user, tokens = activate_customer(
        payload["email"], payload["activation_code"], payload["password"]
    )
    return jsonify(_session_response(user, tokens)), 200


@auth_bp.post("/refresh")
@jwt_required(refresh=True)
def refresh():
    user = get_current_user()
    return jsonify({"data": {"access_token": refresh_access_token(user)}}), 200


@auth_bp.get("/me")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def me():
    user = get_current_user()
    return jsonify({"data": UserResponseSchema().dump(user)}), 200
