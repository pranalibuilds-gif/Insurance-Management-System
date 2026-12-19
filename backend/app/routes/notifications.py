from flask import Blueprint, jsonify, request
from marshmallow import ValidationError

from app.models.enums import UserRole
from app.schemas.notification_schema import (
    NotificationListQuerySchema,
    NotificationResponseSchema,
)
from app.services.notification_service import NotificationService
from app.utils.decorators import get_current_user, role_required
from app.utils.errors import BadRequestError

notifications_bp = Blueprint(
    "notifications", __name__, url_prefix="/api/v1/notifications"
)


def _query_payload() -> dict:
    try:
        return NotificationListQuerySchema().load(request.args)
    except ValidationError as error:
        raise BadRequestError(
            "Invalid notification-list query parameters.", error.messages
        ) from error


@notifications_bp.get("")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def list_notifications():
    filters = _query_payload()
    result, unread_count = NotificationService.list_notifications(
        get_current_user(),
        filters["is_read"],
        filters["page"],
        filters["per_page"],
    )
    return jsonify(
        {
            "data": NotificationResponseSchema(many=True).dump(result.items),
            "meta": {
                "total": result.total,
                "page": result.page,
                "per_page": result.per_page,
                "pages": result.pages,
                "unread_count": unread_count,
            },
        }
    ), 200


@notifications_bp.patch("/<uuid:notification_id>/read")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def mark_notification_read(notification_id):
    notification = NotificationService.mark_read(
        notification_id, get_current_user()
    )
    return jsonify(
        {"data": NotificationResponseSchema().dump(notification)}
    ), 200


@notifications_bp.post("/read-all")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def mark_all_notifications_read():
    updated_count = NotificationService.mark_all_read(get_current_user())
    return jsonify({"data": {"updated_count": updated_count}}), 200
