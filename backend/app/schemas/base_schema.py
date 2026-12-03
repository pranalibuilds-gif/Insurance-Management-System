from marshmallow import Schema, pre_load

from app.utils.security import normalize_email


class EmailNormalizationSchema(Schema):
    @pre_load
    def normalize_identity_fields(self, data, **kwargs):
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        if isinstance(normalized.get("email"), str):
            normalized["email"] = normalize_email(normalized["email"])
        if isinstance(normalized.get("name"), str):
            normalized["name"] = normalized["name"].strip()
        return normalized
