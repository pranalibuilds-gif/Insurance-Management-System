from marshmallow import (
    Schema,
    ValidationError,
    fields,
    pre_load,
    validates_schema,
    validate,
)

from app.models.enums import DocumentType, VerificationStatus


class DocumentUploadSchema(Schema):
    customer_id = fields.UUID(required=True)
    document_type = fields.String(
        required=True,
        validate=validate.OneOf([document_type.value for document_type in DocumentType]),
    )
    claim_id = fields.UUID(required=False, allow_none=True)

    @pre_load
    def normalize_document_type(self, data, **kwargs):
        if isinstance(data, dict) and isinstance(data.get("document_type"), str):
            normalized = dict(data)
            normalized["document_type"] = normalized["document_type"].strip().upper()
            return normalized
        return data

    @validates_schema
    def validate_linkage(self, data, **kwargs):
        document_type = data.get("document_type")
        claim_id = data.get("claim_id")
        if document_type == DocumentType.KYC_ID.value and claim_id is not None:
            raise ValidationError(
                {"claim_id": ["KYC_ID documents cannot be linked to a claim."]}
            )
        if document_type == DocumentType.CLAIM_EVIDENCE.value and claim_id is None:
            raise ValidationError(
                {"claim_id": ["CLAIM_EVIDENCE must be linked to a claim."]}
            )


class DocumentVerifySchema(Schema):
    verification_status = fields.String(
        required=True,
        validate=validate.OneOf(
            [
                VerificationStatus.VERIFIED.value,
                VerificationStatus.REJECTED.value,
            ]
        ),
    )
    notes = fields.String(required=False, allow_none=True)

    @pre_load
    def normalize_fields(self, data, **kwargs):
        if not isinstance(data, dict):
            return data
        normalized = dict(data)
        if isinstance(normalized.get("verification_status"), str):
            normalized["verification_status"] = normalized[
                "verification_status"
            ].strip().upper()
        if isinstance(normalized.get("notes"), str):
            normalized["notes"] = normalized["notes"].strip()
        return normalized


class DocumentListQuerySchema(Schema):
    page = fields.Integer(load_default=1, validate=validate.Range(min=1))
    per_page = fields.Integer(
        load_default=20, validate=validate.Range(min=1, max=100)
    )
    customer_id = fields.UUID(load_default=None, allow_none=True)
    claim_id = fields.UUID(load_default=None, allow_none=True)
    document_type = fields.String(
        load_default=None,
        allow_none=True,
        validate=validate.OneOf([document_type.value for document_type in DocumentType]),
    )
    verification_status = fields.String(
        load_default=None,
        allow_none=True,
        validate=validate.OneOf(
            [status.value for status in VerificationStatus]
        ),
    )

    @pre_load
    def normalize_document_type(self, data, **kwargs):
        if isinstance(data, dict) and isinstance(data.get("document_type"), str):
            normalized = dict(data)
            normalized["document_type"] = normalized["document_type"].strip().upper()
            return normalized
        return data


class DocumentResponseSchema(Schema):
    id = fields.UUID(dump_only=True)
    customer_id = fields.UUID(dump_only=True)
    claim_id = fields.UUID(dump_only=True, allow_none=True)
    document_type = fields.Function(
        lambda document: document.document_type.value, dump_only=True
    )
    file_name = fields.String(dump_only=True)
    mime_type = fields.String(dump_only=True)
    file_size_bytes = fields.Integer(dump_only=True)
    verification_status = fields.Function(
        lambda document: document.verification_status.value, dump_only=True
    )
    verified_by_user_id = fields.UUID(dump_only=True, allow_none=True)
    uploaded_at = fields.DateTime(dump_only=True)
