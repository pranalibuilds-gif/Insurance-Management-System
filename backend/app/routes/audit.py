from flask import Blueprint, jsonify, request
from marshmallow import ValidationError

from app.models.enums import UserRole
from app.schemas.audit_schema import (
    AuditLogListQuerySchema,
    AuditLogResponseSchema,
)
from app.services.audit_service import AuditService
from app.utils.decorators import role_required
from app.utils.errors import BadRequestError

audit_bp = Blueprint("audit", __name__, url_prefix="/api/v1/audit-logs")


def _query_payload() -> dict:
    try:
        return AuditLogListQuerySchema().load(request.args)
    except ValidationError as error:
        raise BadRequestError(
            "Invalid audit-log query parameters.", error.messages
        ) from error


@audit_bp.get("")
@role_required(UserRole.ADMIN)
def list_audit_logs():
    filters = _query_payload()
    result = AuditService.list_audit_logs(
        filters, filters["page"], filters["per_page"]
    )
    return jsonify(
        {
            "data": AuditLogResponseSchema(many=True).dump(result.items),
            "meta": {
                "total": result.total,
                "page": result.page,
                "per_page": result.per_page,
                "pages": result.pages,
            },
        }
    ), 200
