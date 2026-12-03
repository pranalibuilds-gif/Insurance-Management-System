from uuid import UUID

from flask import Blueprint, jsonify, request
from marshmallow import ValidationError

from app.models.enums import UserRole
from app.schemas.policy_schema import (
    PolicyCancelSchema,
    PolicyIssueSchema,
    PolicyListQuerySchema,
    PolicyResponseSchema,
)
from app.services.policy_service import (
    PolicyService,
    get_remaining_coverage_map,
)
from app.utils.decorators import get_current_user, role_required
from app.utils.errors import BadRequestError
from app.utils.schema_validation import load_payload

policies_bp = Blueprint("policies", __name__, url_prefix="/api/v1/policies")


def _query_payload() -> dict:
    try:
        return PolicyListQuerySchema().load(request.args)
    except ValidationError as error:
        raise BadRequestError(
            "Invalid policy-list query parameters.", error.messages
        ) from error


def _policy_response(policy):
    remaining = get_remaining_coverage_map([policy])
    return PolicyResponseSchema(remaining_coverage=remaining).dump(policy)


@policies_bp.post("")
@role_required(UserRole.ADMIN, UserRole.AGENT)
def issue_policy():
    payload = load_payload(PolicyIssueSchema(), request.get_json())
    policy = PolicyService.issue_policy(payload, get_current_user())
    return jsonify({"data": _policy_response(policy)}), 201


@policies_bp.get("")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def list_policies():
    result = PolicyService.list_policies(_query_payload(), get_current_user())
    remaining = get_remaining_coverage_map(result.items)
    return jsonify(
        {
            "data": PolicyResponseSchema(
                many=True, remaining_coverage=remaining
            ).dump(result.items),
            "meta": {
                "total": result.total,
                "page": result.page,
                "per_page": result.per_page,
                "pages": result.pages,
            },
        }
    ), 200


@policies_bp.get("/<uuid:policy_id>")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def get_policy(policy_id: UUID):
    policy = PolicyService.get_policy(policy_id, get_current_user())
    return jsonify({"data": _policy_response(policy)}), 200


@policies_bp.post("/<uuid:policy_id>/cancel")
@role_required(UserRole.ADMIN, UserRole.AGENT)
def cancel_policy(policy_id: UUID):
    payload = load_payload(PolicyCancelSchema(), request.get_json())
    policy = PolicyService.cancel_policy(
        policy_id, payload["cancellation_reason"], get_current_user()
    )
    return jsonify({"data": _policy_response(policy)}), 200


@policies_bp.post("/<uuid:policy_id>/renew")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def renew_policy(policy_id: UUID):
    policy = PolicyService.renew_policy(policy_id, get_current_user())
    return jsonify({"data": _policy_response(policy)}), 201
