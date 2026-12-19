from flask import Blueprint, Response, jsonify, request
from marshmallow import ValidationError

from app.models.enums import UserRole
from app.schemas.report_schema import (
    CSVExportQuerySchema,
    DashboardQuerySchema,
    DashboardSummarySchema,
)
from app.services.report_service import ReportService
from app.utils.decorators import get_current_user, role_required
from app.utils.errors import BadRequestError, UnprocessableEntityError

reports_bp = Blueprint("reports", __name__, url_prefix="/api/v1/reports")


def _query_payload() -> dict:
    try:
        return DashboardQuerySchema().load(request.args)
    except ValidationError as error:
        raise BadRequestError(
            "Invalid dashboard query parameters.", error.messages
        ) from error


def _export_query_payload() -> dict:
    try:
        return CSVExportQuerySchema().load(request.args)
    except ValidationError as error:
        raise UnprocessableEntityError(
            "Invalid CSV export query parameters.", error.messages
        ) from error


def _csv_attachment(content: str, filename: str) -> Response:
    response = Response(
        content,
        content_type="text/csv; charset=utf-8",
    )
    response.headers["Content-Disposition"] = (
        f'attachment; filename="{filename}"'
    )
    return response


@reports_bp.get("/dashboard")
@role_required(UserRole.ADMIN, UserRole.AGENT)
def dashboard_summary():
    summary = ReportService.get_dashboard_summary(
        get_current_user(), _query_payload()["months"]
    )
    return jsonify({"data": DashboardSummarySchema().dump(summary)}), 200


@reports_bp.get("/exports/payments.csv")
@role_required(UserRole.ADMIN, UserRole.AGENT)
def export_payments_csv():
    content = ReportService.export_payments_csv(
        _export_query_payload(), get_current_user()
    )
    return _csv_attachment(content, "payments.csv")


@reports_bp.get("/exports/claims.csv")
@role_required(UserRole.ADMIN, UserRole.AGENT)
def export_claims_csv():
    content = ReportService.export_claims_csv(
        _export_query_payload(), get_current_user()
    )
    return _csv_attachment(content, "claims.csv")

