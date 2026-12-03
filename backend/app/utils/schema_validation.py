from marshmallow import Schema, ValidationError

from app.utils.errors import UnprocessableEntityError


def load_payload(schema: Schema, payload):
    try:
        return schema.load(payload)
    except ValidationError as error:
        raise UnprocessableEntityError(
            "The request payload is invalid.", details=error.messages
        ) from error
