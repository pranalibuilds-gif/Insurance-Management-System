from io import BytesIO
from uuid import UUID

from flask import current_app
from sqlalchemy import and_, or_, select
from sqlalchemy.exc import IntegrityError
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import Claim, Customer, Document, User
from app.models.enums import DocumentType, UserRole, VerificationStatus
from app.services.audit_service import AuditService
from app.services.notification_service import NotificationService
from app.services.storage_service import (
    MAX_FILE_SIZE_BYTES,
    LocalDiskStorageProvider,
    StorageProvider,
)
from app.utils.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnprocessableEntityError,
)
from app.utils.pagination import PaginationResult, paginate_query


def _storage_provider() -> StorageProvider:
    return LocalDiskStorageProvider(current_app.config["UPLOAD_DIR"])


def _require_reader(actor_user: User) -> None:
    if not actor_user.is_active or actor_user.role not in (
        UserRole.ADMIN,
        UserRole.AGENT,
        UserRole.CUSTOMER,
    ):
        raise ForbiddenError("Authenticated user access is required.")


def _can_read_document(
    document: Document, actor_user: User
) -> bool:
    if actor_user.role is UserRole.ADMIN:
        return True
    customer = document.customer
    if actor_user.role is UserRole.CUSTOMER:
        return customer.user_id == actor_user.id
    if actor_user.role is UserRole.AGENT:
        if customer.assigned_agent_id == actor_user.id:
            return True
        return (
            document.document_type is DocumentType.CLAIM_EVIDENCE
            and document.claim is not None
            and document.claim.assigned_agent_id == actor_user.id
        )
    return False


def _require_document_read_access(document: Document, actor_user: User) -> None:
    _require_reader(actor_user)
    if not _can_read_document(document, actor_user):
        raise NotFoundError("Document not found.")


class DocumentService:
    @staticmethod
    def upload_document(
        data: dict,
        uploaded_file,
        actor_user: User,
        storage: StorageProvider | None = None,
    ) -> Document:
        _require_reader(actor_user)
        try:
            document_type = DocumentType(data["document_type"])
        except (KeyError, ValueError) as error:
            raise UnprocessableEntityError(
                "document_type must be KYC_ID or CLAIM_EVIDENCE."
            ) from error
        customer = db.session.execute(
            select(Customer).where(Customer.id == data["customer_id"])
        ).scalar_one_or_none()
        if customer is None:
            raise NotFoundError("Customer not found.")

        claim = None
        claim_id = data.get("claim_id")
        if document_type is DocumentType.CLAIM_EVIDENCE:
            claim = db.session.execute(
                select(Claim).where(Claim.id == claim_id)
            ).scalar_one_or_none()
            if claim is None or claim.policy.customer_id != customer.id:
                raise NotFoundError("Claim not found for this customer.")

        DocumentService._authorize_upload(
            customer, document_type, claim, actor_user
        )
        if uploaded_file is None or not uploaded_file.filename:
            raise UnprocessableEntityError("A document file is required.")
        safe_filename = secure_filename(uploaded_file.filename)
        if not safe_filename:
            raise UnprocessableEntityError("The uploaded filename is invalid.")

        payload = uploaded_file.read(MAX_FILE_SIZE_BYTES + 1)
        if len(payload) > MAX_FILE_SIZE_BYTES:
            raise UnprocessableEntityError(
                "Document files must not exceed 10 MiB."
            )
        content_type = uploaded_file.content_type or ""
        provider = storage or _storage_provider()
        stored_path = provider.save(
            BytesIO(payload), safe_filename, content_type
        )
        document = Document(
            customer_id=customer.id,
            claim_id=claim.id if claim is not None else None,
            uploaded_by_user_id=actor_user.id,
            document_type=document_type,
            file_name=safe_filename,
            stored_path=stored_path,
            mime_type=content_type.split(";", 1)[0].strip().lower(),
            file_size_bytes=len(payload),
        )
        try:
            db.session.add(document)
            db.session.flush()
            AuditService.log(
                action="DOCUMENT_UPLOADED",
                entity_type="Document",
                entity_id=document.id,
                changes={
                    "customer_id": str(customer.id),
                    "claim_id": str(claim.id) if claim is not None else None,
                    "document_type": document_type.value,
                    "file_name": safe_filename,
                    "mime_type": document.mime_type,
                    "file_size_bytes": len(payload),
                },
                actor_user=actor_user,
            )
            db.session.commit()
            return document
        except IntegrityError as error:
            db.session.rollback()
            provider.delete(stored_path)
            raise ConflictError("The document could not be recorded.") from error
        except Exception:
            db.session.rollback()
            provider.delete(stored_path)
            raise

    @staticmethod
    def _authorize_upload(
        customer: Customer,
        document_type: DocumentType,
        claim: Claim | None,
        actor_user: User,
    ) -> None:
        if actor_user.role is UserRole.ADMIN:
            return
        if actor_user.role is UserRole.CUSTOMER:
            if customer.user_id != actor_user.id:
                raise NotFoundError("Customer not found.")
            if (
                document_type is DocumentType.CLAIM_EVIDENCE
                and (claim is None or claim.policy.customer_id != customer.id)
            ):
                raise NotFoundError("Claim not found for this customer.")
            return
        if actor_user.role is UserRole.AGENT:
            if customer.assigned_agent_id == actor_user.id:
                return
        raise NotFoundError("Customer not found.")

    @staticmethod
    def list_documents(
        filters: dict, actor_user: User
    ) -> PaginationResult[Document]:
        _require_reader(actor_user)
        statement = (
            select(Document)
            .join(Document.customer)
            .outerjoin(Document.claim)
        )
        if actor_user.role is UserRole.CUSTOMER:
            statement = statement.where(Customer.user_id == actor_user.id)
        elif actor_user.role is UserRole.AGENT:
            portfolio_access = Customer.assigned_agent_id == actor_user.id
            reassigned_claim_access = and_(
                Document.document_type == DocumentType.CLAIM_EVIDENCE,
                Document.claim_id.is_not(None),
                Claim.assigned_agent_id == actor_user.id,
            )
            statement = statement.where(
                or_(portfolio_access, reassigned_claim_access)
            )

        if filters.get("customer_id") is not None:
            statement = statement.where(
                Document.customer_id == filters["customer_id"]
            )
        if filters.get("claim_id") is not None:
            statement = statement.where(Document.claim_id == filters["claim_id"])
        if filters.get("document_type") is not None:
            statement = statement.where(
                Document.document_type == DocumentType(filters["document_type"])
            )
        if filters.get("verification_status") is not None:
            statement = statement.where(
                Document.verification_status
                == VerificationStatus(filters["verification_status"])
            )
        statement = statement.order_by(Document.uploaded_at.desc(), Document.id)
        return paginate_query(statement, filters["page"], filters["per_page"])

    @staticmethod
    def get_document(
        document_id: UUID, actor_user: User
    ) -> Document:
        _require_reader(actor_user)
        document = db.session.execute(
            select(Document).where(Document.id == document_id)
        ).scalar_one_or_none()
        if document is None:
            raise NotFoundError("Document not found.")
        _require_document_read_access(document, actor_user)
        return document

    @staticmethod
    def verify_document(
        document_id: UUID,
        verification_status: str,
        notes: str | None,
        actor_user: User,
    ) -> Document:
        if not actor_user.is_active or actor_user.role not in (
            UserRole.ADMIN,
            UserRole.AGENT,
        ):
            raise ForbiddenError("Administrator or portfolio agent access is required.")
        try:
            document = db.session.execute(
                select(Document)
                .where(Document.id == document_id)
                .with_for_update()
            ).scalar_one_or_none()
            if document is None:
                raise NotFoundError("Document not found.")
            if (
                actor_user.role is UserRole.AGENT
                and document.customer.assigned_agent_id != actor_user.id
            ):
                raise NotFoundError("Document not found.")

            old_status = document.verification_status
            try:
                new_status = VerificationStatus(verification_status)
            except ValueError as error:
                raise UnprocessableEntityError(
                    "verification_status must be VERIFIED or REJECTED."
                ) from error
            document.verification_status = new_status
            document.verified_by_user_id = actor_user.id
            db.session.flush()
            AuditService.log(
                action="DOCUMENT_VERIFIED",
                entity_type="Document",
                entity_id=document.id,
                changes={
                    "verification_status": {
                        "before": old_status.value,
                        "after": new_status.value,
                    },
                    "notes": notes,
                },
                actor_user=actor_user,
            )
            if old_status is not new_status:
                event_type = (
                    "DOCUMENT_VERIFIED"
                    if new_status is VerificationStatus.VERIFIED
                    else "DOCUMENT_REJECTED"
                )
                NotificationService.notify(
                    document.customer.user_id,
                    event_type,
                    (
                        "Document verified"
                        if new_status is VerificationStatus.VERIFIED
                        else "Document rejected"
                    ),
                    f"Document {document.file_name} was "
                    f"{new_status.value.lower()}.",
                    "Document",
                    document.id,
                )
            db.session.commit()
            return document
        except Exception:
            db.session.rollback()
            raise
