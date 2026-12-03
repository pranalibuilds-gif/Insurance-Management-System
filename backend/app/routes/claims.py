from uuid import UUID

from flask import Blueprint, jsonify, request
from marshmallow import ValidationError

from app.models.enums import UserRole
from app.schemas.claim_schema import (
    ClaimAdjudicateSchema,
    ClaimListQuerySchema,
    ClaimReassignSchema,
    ClaimResponseSchema,
    ClaimSubmitSchema,
    ReassignedClaimResponseSchema,
)
from app.services.claim_service import ClaimService
from app.services.policy_service import get_remaining_coverage_map
from app.utils.decorators import get_current_user, role_required
from app.utils.errors import BadRequestError
from app.utils.schema_validation import load_payload

claims_bp = Blueprint("claims", __name__, url_prefix="/api/v1/claims")


def _query_payload() -> dict:
    try:
        return ClaimListQuerySchema().load(request.args)
    except ValidationError as error:
        raise BadRequestError(
            "Invalid claim-list query parameters.", error.messages
        ) from error


def _claim_response(claim, actor_user, remaining_coverage=None):
    schema = (
        ReassignedClaimResponseSchema()
        if ClaimService.is_reassigned_claim(claim, actor_user)
        else ClaimResponseSchema()
    )
    response = schema.dump(claim)
    if remaining_coverage is None:
        remaining_coverage = get_remaining_coverage_map([claim.policy])
    response["policy"]["remaining_coverage"] = str(
        remaining_coverage[claim.policy.id]
    )
    return response


@claims_bp.post("")
@role_required(UserRole.CUSTOMER)
def submit_claim():
    payload = load_payload(ClaimSubmitSchema(), request.get_json())
    claim = ClaimService.submit_claim(payload, get_current_user())
    return jsonify({"data": _claim_response(claim, get_current_user())}), 201


@claims_bp.get("")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def list_claims():
    actor_user = get_current_user()
    result = ClaimService.list_claims(_query_payload(), actor_user)
    policies = {
        claim.policy.id: claim.policy
        for claim in result.items
    }
    remaining_coverage = get_remaining_coverage_map(list(policies.values()))
    return jsonify(
        {
            "data": [
                _claim_response(claim, actor_user, remaining_coverage)
                for claim in result.items
            ],
            "meta": {
                "total": result.total,
                "page": result.page,
                "per_page": result.per_page,
                "pages": result.pages,
            },
        }
    ), 200


@claims_bp.get("/<uuid:claim_id>")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def get_claim(claim_id: UUID):
    actor_user = get_current_user()
    claim = ClaimService.get_claim(claim_id, actor_user)
    return jsonify({"data": _claim_response(claim, actor_user)}), 200


@claims_bp.post("/<uuid:claim_id>/reassign")
@role_required(UserRole.ADMIN)
def reassign_claim(claim_id: UUID):
    payload = load_payload(ClaimReassignSchema(), request.get_json())
    claim = ClaimService.reassign_claim(
        claim_id, payload["assigned_agent_id"], get_current_user()
    )
    return jsonify({"data": _claim_response(claim, get_current_user())}), 200


@claims_bp.patch("/<uuid:claim_id>/adjudicate")
@role_required(UserRole.ADMIN, UserRole.AGENT)
def adjudicate_claim(claim_id: UUID):
    payload = load_payload(ClaimAdjudicateSchema(), request.get_json())
    claim = ClaimService.adjudicate_claim(
        claim_id, payload, get_current_user()
    )
    return jsonify({"data": _claim_response(claim, get_current_user())}), 200
