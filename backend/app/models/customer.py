from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import CreatedAt, UUIDPrimaryKey
from app.models.enums import KycStatus

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.policy import Policy
    from app.models.user import User


class Customer(UUIDPrimaryKey, CreatedAt, db.Model):
    __tablename__ = "customers"
    __table_args__ = (
        CheckConstraint(
            "email = lower(trim(email))", name="normalized_email"
        ),
        CheckConstraint(
            "(activation_code_hash IS NULL AND activation_expires_at IS NULL) OR "
            "(activation_code_hash IS NOT NULL AND activation_expires_at IS NOT NULL)",
            name="activation_fields_consistent",
        ),
        Index("ix_customers_assigned_agent_id", "assigned_agent_id"),
        Index("ix_customers_kyc_status", "kyc_status"),
    )

    user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), unique=True
    )
    assigned_agent_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    dob: Mapped[date | None] = mapped_column(Date)
    phone: Mapped[str | None] = mapped_column(String(32))
    address: Mapped[str | None] = mapped_column(Text)
    kyc_status: Mapped[KycStatus] = mapped_column(
        Enum(
            KycStatus,
            name="kyc_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        ),
        nullable=False,
        default=KycStatus.PENDING,
        server_default=KycStatus.PENDING.value,
    )
    activation_code_hash: Mapped[str | None] = mapped_column(String(64))
    activation_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )

    user: Mapped[User | None] = relationship(
        "User", back_populates="customer_profile", foreign_keys=[user_id]
    )
    assigned_agent: Mapped[User | None] = relationship(
        "User", back_populates="assigned_customers", foreign_keys=[assigned_agent_id]
    )
    policies: Mapped[list[Policy]] = relationship("Policy", back_populates="customer")
    documents: Mapped[list[Document]] = relationship(
        "Document", back_populates="customer"
    )
