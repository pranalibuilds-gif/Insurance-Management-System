from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Enum, Index, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import CreatedAt, UUIDPrimaryKey
from app.models.enums import UserRole

if TYPE_CHECKING:
    from app.models.audit import AuditLog
    from app.models.claim import Claim
    from app.models.customer import Customer
    from app.models.document import Document


class User(UUIDPrimaryKey, CreatedAt, db.Model):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "email = lower(trim(email))", name="normalized_email"
        ),
        Index("ix_users_role_active", "role", "is_active"),
    )

    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[UserRole] = mapped_column(
        Enum(
            UserRole,
            name="user_role",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        ),
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=db.true()
    )

    customer_profile: Mapped[Customer | None] = relationship(
        "Customer", back_populates="user", uselist=False, foreign_keys="Customer.user_id"
    )
    assigned_customers: Mapped[list[Customer]] = relationship(
        "Customer",
        back_populates="assigned_agent",
        foreign_keys="Customer.assigned_agent_id",
    )
    assigned_claims: Mapped[list[Claim]] = relationship(
        "Claim", back_populates="assigned_agent", foreign_keys="Claim.assigned_agent_id"
    )
    uploaded_documents: Mapped[list[Document]] = relationship(
        "Document", back_populates="uploaded_by", foreign_keys="Document.uploaded_by_user_id"
    )
    verified_documents: Mapped[list[Document]] = relationship(
        "Document", back_populates="verified_by", foreign_keys="Document.verified_by_user_id"
    )
    audit_logs: Mapped[list[AuditLog]] = relationship(
        "AuditLog", back_populates="actor"
    )
