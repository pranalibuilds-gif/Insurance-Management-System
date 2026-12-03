from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import CreatedAt, UUIDPrimaryKey
from app.models.enums import PaymentStatus

if TYPE_CHECKING:
    from app.models.policy import Policy
    from app.models.user import User


class PremiumPayment(UUIDPrimaryKey, CreatedAt, db.Model):
    __tablename__ = "premium_payments"
    __table_args__ = (
        CheckConstraint("amount > 0", name="positive_amount"),
        Index(
            "uq_one_paid_payment_per_policy",
            "policy_id",
            unique=True,
            postgresql_where=text("payment_status = 'PAID'"),
            sqlite_where=text("payment_status = 'PAID'"),
        ),
        Index("ix_premium_payments_payment_date", "payment_date"),
    )

    policy_id: Mapped[UUID] = mapped_column(
        ForeignKey("policies.id", ondelete="RESTRICT"), nullable=False
    )
    transaction_ref: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    payment_status: Mapped[PaymentStatus] = mapped_column(
        Enum(
            PaymentStatus,
            name="payment_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        ),
        nullable=False,
    )
    payment_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    initiated_by_user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    policy: Mapped[Policy] = relationship("Policy", back_populates="payments")
    initiated_by: Mapped[User] = relationship("User", foreign_keys=[initiated_by_user_id])
