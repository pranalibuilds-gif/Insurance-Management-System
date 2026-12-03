from flask import Blueprint, jsonify, request
from marshmallow import ValidationError

from app.models.enums import UserRole
from app.schemas.report_schema import (
    DashboardQuerySchema,
    DashboardSummarySchema,
)
from app.services.report_service import ReportService
from app.utils.decorators import get_current_user, role_required
from app.utils.errors import BadRequestError

reports_bp = Blueprint("reports", __name__, url_prefix="/api/v1/reports")


def _query_payload() -> dict:
    try:
        return DashboardQuerySchema().load(request.args)
    except ValidationError as error:
        raise BadRequestError(
            "Invalid dashboard query parameters.", error.messages
        ) from error


@reports_bp.get("/dashboard")
@role_required(UserRole.ADMIN, UserRole.AGENT)
def dashboard_summary():
    summary = ReportService.get_dashboard_summary(
        get_current_user(), _query_payload()["months"]
    )
    return jsonify({"data": DashboardSummarySchema().dump(summary)}), 200

