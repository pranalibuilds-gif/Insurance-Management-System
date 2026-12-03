from uuid import UUID

from flask import Blueprint, current_app, jsonify, request, send_file
from marshmallow import ValidationError

from app.models.enums import UserRole
from app.schemas.document_schema import (
    DocumentListQuerySchema,
    DocumentResponseSchema,
    DocumentUploadSchema,
    DocumentVerifySchema,
)
from app.services.document_service import DocumentService
from app.services.storage_service import LocalDiskStorageProvider
from app.utils.decorators import get_current_user, role_required
from app.utils.errors import BadRequestError
from app.utils.schema_validation import load_payload

documents_bp = Blueprint("documents", __name__, url_prefix="/api/v1/documents")


def _query_payload() -> dict:
    try:
        return DocumentListQuerySchema().load(request.args)
    except ValidationError as error:
        raise BadRequestError(
            "Invalid document-list query parameters.", error.messages
        ) from error


@documents_bp.post("")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def upload_document():
    payload = load_payload(
        DocumentUploadSchema(), request.form.to_dict()
    )
    document = DocumentService.upload_document(
        payload, request.files.get("file"), get_current_user()
    )
    return jsonify({"data": DocumentResponseSchema().dump(document)}), 201


@documents_bp.get("")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def list_documents():
    result = DocumentService.list_documents(
        _query_payload(), get_current_user()
    )
    return jsonify(
        {
            "data": DocumentResponseSchema(many=True).dump(result.items),
            "meta": {
                "total": result.total,
                "page": result.page,
                "per_page": result.per_page,
                "pages": result.pages,
            },
        }
    ), 200


@documents_bp.get("/<uuid:document_id>/download")
@role_required(UserRole.ADMIN, UserRole.AGENT, UserRole.CUSTOMER)
def download_document(document_id: UUID):
    document = DocumentService.get_document(document_id, get_current_user())
    provider = LocalDiskStorageProvider(current_app.config["UPLOAD_DIR"])
    stream = provider.open(document.stored_path)
    response = send_file(
        stream,
        as_attachment=True,
        download_name=document.file_name,
        mimetype=document.mime_type,
        conditional=False,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "private, no-store"
    return response


@documents_bp.patch("/<uuid:document_id>/verify")
@role_required(UserRole.ADMIN, UserRole.AGENT)
def verify_document(document_id: UUID):
    payload = load_payload(DocumentVerifySchema(), request.get_json())
    document = DocumentService.verify_document(
        document_id,
        payload["verification_status"],
        payload.get("notes"),
        get_current_user(),
    )
    return jsonify({"data": DocumentResponseSchema().dump(document)}), 200
