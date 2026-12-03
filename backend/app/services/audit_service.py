import re
from collections.abc import Mapping
from datetime import date, datetime, time, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select

from app.extensions import db
from app.models import AuditLog, User
from app.utils.pagination import PaginationResult, paginate_query

_SENSITIVE_KEY = re.compile(
    r"password|token|secret|activation_code", re.IGNORECASE
)


def redact_sensitive_data(payload: Any) -> Any:
    if isinstance(payload, Mapping):
        return {
            key: (
                "[REDACTED]"
                if isinstance(key, str) and _SENSITIVE_KEY.search(key)
                else redact_sensitive_data(value)
            )
            for key, value in payload.items()
        }
    if isinstance(payload, list):
        return [redact_sensitive_data(value) for value in payload]
    if isinstance(payload, tuple):
        return tuple(redact_sensitive_data(value) for value in payload)
    return payload


class AuditService:
    @staticmethod
    def log(
        action: str,
        entity_type: str,
        entity_id: UUID,
        changes: dict[str, Any] | None = None,
        actor_user: User | None = None,
    ) -> AuditLog:
        actor_role = actor_user.role.value if actor_user is not None else None
        entry = AuditLog(
            actor_user_id=actor_user.id if actor_user is not None else None,
            actor_role=actor_role,
            action=action,
            entity_type=entity_type,
            entity_id=entity_id,
            changes=redact_sensitive_data(changes or {}),
        )
        db.session.add(entry)
        return entry

    @staticmethod
    def list_audit_logs(
        filters: dict, page: int, per_page: int
    ) -> PaginationResult[AuditLog]:
        statement = select(AuditLog)
        if filters.get("action"):
            statement = statement.where(AuditLog.action == filters["action"])
        if filters.get("entity_type"):
            statement = statement.where(
                AuditLog.entity_type == filters["entity_type"]
            )
        if filters.get("entity_id") is not None:
            statement = statement.where(
                AuditLog.entity_id == filters["entity_id"]
            )
        if filters.get("actor_user_id") is not None:
            statement = statement.where(
                AuditLog.actor_user_id == filters["actor_user_id"]
            )

        from_date = filters.get("from_date")
        if from_date is not None:
            from_start = datetime.combine(
                from_date, time.min, tzinfo=timezone.utc
            )
            statement = statement.where(AuditLog.created_at >= from_start)
        start_at = filters.get("start_at")
        if start_at is not None:
            statement = statement.where(
                AuditLog.created_at >= _ensure_utc(start_at)
            )

        end_at = filters.get("end_at")
        to_date = filters.get("to_date")
        if to_date is not None:
            end_before = datetime.combine(
                date.fromordinal(to_date.toordinal() + 1),
                time.min,
                tzinfo=timezone.utc,
            )
            statement = statement.where(AuditLog.created_at < end_before)
        if end_at is not None:
            statement = statement.where(
                AuditLog.created_at <= _ensure_utc(end_at)
            )

        statement = statement.order_by(
            AuditLog.created_at.desc(), AuditLog.id.desc()
        )
        return paginate_query(statement, page, per_page)


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
