from uuid import UUID

from flask import Blueprint, jsonify, request, send_file
from marshmallow import ValidationError

from app.models.enums import UserRole
from app.schemas.endorsement_schema import (
    PolicyEndorsementCreateSchema,
    PolicyEndorsementListQuerySchema,
    PolicyEndorsementResponseSchema,
)
from app.schemas.policy_schema import (
    PolicyCancelSchema,
    PolicyIssueSchema,
    PolicyListQuerySchema,
    PolicyResponseSchema,
)
from app.services.endorsement_service import EndorsementService
from app.services.pdf_service import generate_policy_certificate_pdf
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


def _endorsement_query_payload() -> dict:
    try:
        return PolicyEndorsementListQuerySchema().load(request.args)
    except ValidationError as error:
        raise BadRequestError(
            "Invalid endorsement-list query parameters.", error.messages
        ) from error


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


@policies_bp.get("/<uuid:policy_id>/certificate.pdf")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def get_policy_certificate(policy_id: UUID):
    policy, product_version, customer, endorsements = (
        PolicyService.get_policy_certificate_data(
            policy_id, get_current_user()
        )
    )
    pdf = generate_policy_certificate_pdf(
        policy, product_version, customer, endorsements
    )
    return send_file(
        pdf,
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"{policy.policy_number}-certificate.pdf",
    )


@policies_bp.post("/<uuid:policy_id>/endorsements")
@role_required(UserRole.ADMIN)
def create_endorsement(policy_id: UUID):
    payload = load_payload(
        PolicyEndorsementCreateSchema(), request.get_json()
    )
    endorsement = EndorsementService.create_endorsement(
        policy_id, payload, get_current_user()
    )
    return jsonify(
        {"data": PolicyEndorsementResponseSchema().dump(endorsement)}
    ), 201


@policies_bp.get("/<uuid:policy_id>/endorsements")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def list_endorsements(policy_id: UUID):
    filters = _endorsement_query_payload()
    result = EndorsementService.list_endorsements(
        policy_id,
        filters["page"],
        filters["per_page"],
        get_current_user(),
    )
    return jsonify(
        {
            "data": PolicyEndorsementResponseSchema(many=True).dump(
                result.items
            ),
            "meta": {
                "total": result.total,
                "page": result.page,
                "per_page": result.per_page,
                "pages": result.pages,
            },
        }
    ), 200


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
