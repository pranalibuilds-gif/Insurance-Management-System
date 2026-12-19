from marshmallow import Schema, fields, validate


class NotificationListQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(
        load_default=20, validate=validate.Range(min=1, max=100)
    )
    is_read = fields.Boolean(load_default=None, allow_none=True)


class NotificationResponseSchema(Schema):
    id = fields.UUID(dump_only=True)
    event_type = fields.String(dump_only=True)
    title = fields.String(dump_only=True)
    message = fields.String(dump_only=True)
    entity_type = fields.String(dump_only=True, allow_none=True)
    entity_id = fields.UUID(dump_only=True, allow_none=True)
    is_read = fields.Boolean(dump_only=True)
    read_at = fields.DateTime(dump_only=True, allow_none=True)
    created_at = fields.DateTime(dump_only=True)
