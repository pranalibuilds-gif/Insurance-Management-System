from datetime import datetime

from marshmallow import (
    Schema,
    ValidationError,
    fields,
    validates,
    validates_schema,
    validate,
)

from app.services.audit_service import redact_sensitive_data


class AuditLogListQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(
        load_default=20, validate=validate.Range(min=1, max=100)
    )
    action = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=100)
    )
    entity_type = fields.String(
        load_default=None, allow_none=True, validate=validate.Length(max=64)
    )
    entity_id = fields.UUID(load_default=None, allow_none=True)
    actor_user_id = fields.UUID(load_default=None, allow_none=True)
    from_date = fields.Date(load_default=None, allow_none=True)
    to_date = fields.Date(load_default=None, allow_none=True)
    start_at = fields.DateTime(
        load_default=None, allow_none=True, format="iso"
    )
    end_at = fields.DateTime(load_default=None, allow_none=True, format="iso")

    @validates("start_at")
    def validate_start_timezone(self, value: datetime | None, **kwargs):
        del kwargs
        if value is not None and (
            value.tzinfo is None or value.utcoffset() is None
        ):
            raise ValidationError("start_at must include a UTC offset.")

    @validates("end_at")
    def validate_end_timezone(self, value: datetime | None, **kwargs):
        del kwargs
        if value is not None and (
            value.tzinfo is None or value.utcoffset() is None
        ):
            raise ValidationError("end_at must include a UTC offset.")

    @validates_schema
    def validate_date_ranges(self, data, **kwargs):
        del kwargs
        from_date = data.get("from_date")
        to_date = data.get("to_date")
        if from_date is not None and to_date is not None and from_date > to_date:
            raise ValidationError(
                {"to_date": ["to_date must be on or after from_date."]}
            )
        start_at = data.get("start_at")
        end_at = data.get("end_at")
        if start_at is not None and end_at is not None and start_at > end_at:
            raise ValidationError(
                {"end_at": ["end_at must be on or after start_at."]}
            )


class AuditLogResponseSchema(Schema):
    id = fields.UUID(dump_only=True)
    actor_user_id = fields.UUID(dump_only=True, allow_none=True)
    actor_role = fields.String(dump_only=True, allow_none=True)
    action = fields.String(dump_only=True)
    entity_type = fields.String(dump_only=True)
    entity_id = fields.UUID(dump_only=True)
    changes = fields.Method("get_redacted_changes", dump_only=True)
    created_at = fields.DateTime(dump_only=True)

    def get_redacted_changes(self, audit_log) -> dict:
        return redact_sensitive_data(audit_log.changes)
