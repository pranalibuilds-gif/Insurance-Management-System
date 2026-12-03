from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import CreatedAt, UUIDPrimaryKey
from app.models.enums import DocumentType, VerificationStatus

if TYPE_CHECKING:
    from app.models.claim import Claim
    from app.models.customer import Customer
    from app.models.policy import Policy
    from app.models.user import User


class Document(UUIDPrimaryKey, CreatedAt, db.Model):
    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint("file_size_bytes > 0", name="positive_file_size"),
        CheckConstraint(
            "(document_type = 'KYC_ID' AND claim_id IS NULL AND policy_id IS NULL) "
            "OR (document_type = 'CLAIM_EVIDENCE' AND claim_id IS NOT NULL)",
            name="document_linkage",
        ),
        CheckConstraint(
            "(verification_status = 'PENDING' AND verified_by_user_id IS NULL) OR "
            "(verification_status IN ('VERIFIED', 'REJECTED') "
            "AND verified_by_user_id IS NOT NULL)",
            name="verification_actor",
        ),
        Index("ix_documents_customer_id_type", "customer_id", "document_type"),
        Index("ix_documents_claim_id", "claim_id"),
    )

    customer_id: Mapped[UUID] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False
    )
    policy_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("policies.id", ondelete="RESTRICT")
    )
    claim_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("claims.id", ondelete="RESTRICT")
    )
    uploaded_by_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    document_type: Mapped[DocumentType] = mapped_column(
        Enum(
            DocumentType,
            name="document_type",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        ),
        nullable=False,
    )
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    stored_path: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    verification_status: Mapped[VerificationStatus] = mapped_column(
        Enum(
            VerificationStatus,
            name="verification_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        ),
        nullable=False,
        default=VerificationStatus.PENDING,
        server_default=VerificationStatus.PENDING.value,
    )
    verified_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=db.func.now()
    )

    customer: Mapped[Customer] = relationship(
        "Customer", back_populates="documents"
    )
    policy: Mapped[Policy | None] = relationship(
        "Policy", back_populates="documents"
    )
    claim: Mapped[Claim | None] = relationship("Claim", back_populates="documents")
    uploaded_by: Mapped[User] = relationship(
        "User", back_populates="uploaded_documents", foreign_keys=[uploaded_by_user_id]
    )
    verified_by: Mapped[User | None] = relationship(
        "User", back_populates="verified_documents", foreign_keys=[verified_by_user_id]
    )
