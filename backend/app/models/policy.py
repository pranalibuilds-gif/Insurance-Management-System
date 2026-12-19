from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import CreatedAt, UUIDPrimaryKey
from app.models.enums import PolicyStatus, PolicyType

if TYPE_CHECKING:
    from app.models.claim import Claim
    from app.models.customer import Customer
    from app.models.document import Document
    from app.models.payment import PremiumPayment
    from app.models.product import PolicyProduct
    from app.models.product_version import PolicyProductVersion


def _policy_number() -> str:
    return f"POL-{uuid4().hex[:12].upper()}"


class Policy(UUIDPrimaryKey, CreatedAt, db.Model):
    __tablename__ = "policies"
    __table_args__ = (
        CheckConstraint("coverage_amount > 0", name="positive_coverage"),
        CheckConstraint("premium_amount > 0", name="positive_premium"),
        CheckConstraint("duration_days > 0", name="positive_duration"),
        CheckConstraint(
            "(status = 'PENDING_PAYMENT' AND start_date IS NULL AND end_date IS NULL "
            "AND cancelled_at IS NULL) OR "
            "(status = 'ACTIVE' AND start_date IS NOT NULL AND end_date IS NOT NULL "
            "AND end_date > start_date AND cancelled_at IS NULL) OR "
            "(status = 'CANCELLED' AND cancelled_at IS NOT NULL AND "
            "((start_date IS NULL AND end_date IS NULL) OR "
            "(start_date IS NOT NULL AND end_date IS NOT NULL "
            "AND end_date > start_date)))",
            name="lifecycle_dates",
        ),
        Index("ix_policies_customer_id_status", "customer_id", "status"),
        Index("ix_policies_product_id", "product_id"),
        Index("ix_policies_product_version_id", "product_version_id"),
    )

    policy_number: Mapped[str] = mapped_column(
        String(24), nullable=False, unique=True, default=_policy_number
    )
    customer_id: Mapped[UUID] = mapped_column(
        ForeignKey("customers.id", ondelete="RESTRICT"), nullable=False
    )
    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("policy_products.id", ondelete="RESTRICT"), nullable=False
    )
    product_version_id: Mapped[UUID] = mapped_column(
        ForeignKey("policy_product_versions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    renewed_from_policy_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("policies.id", ondelete="RESTRICT")
    )
    policy_type: Mapped[PolicyType] = mapped_column(
        Enum(
            PolicyType,
            name="policy_type",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        ),
        nullable=False,
    )
    coverage_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )
    premium_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )
    duration_days: Mapped[int] = mapped_column(nullable=False)
    override_notes: Mapped[str | None] = mapped_column(String(1000))
    status: Mapped[PolicyStatus] = mapped_column(
        Enum(
            PolicyStatus,
            name="policy_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        ),
        nullable=False,
        default=PolicyStatus.PENDING_PAYMENT,
        server_default=PolicyStatus.PENDING_PAYMENT.value,
    )
    start_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    customer: Mapped[Customer] = relationship("Customer", back_populates="policies")
    product: Mapped[PolicyProduct] = relationship(
        "PolicyProduct", back_populates="policies"
    )
    product_version: Mapped[PolicyProductVersion] = relationship(
        "PolicyProductVersion", back_populates="policies"
    )
    renewed_from: Mapped[Policy | None] = relationship(
        "Policy", remote_side="Policy.id", back_populates="renewals"
    )
    renewals: Mapped[list[Policy]] = relationship(
        "Policy", back_populates="renewed_from"
    )
    payments: Mapped[list[PremiumPayment]] = relationship(
        "PremiumPayment", back_populates="policy"
    )
    claims: Mapped[list[Claim]] = relationship("Claim", back_populates="policy")
    documents: Mapped[list[Document]] = relationship(
        "Document", back_populates="policy"
    )

    @property
    def effective_status(self) -> str:
        if (
            self.status is PolicyStatus.ACTIVE
            and self.end_date is not None
        ):
            end_date = self.end_date
            if end_date.tzinfo is None:
                end_date = end_date.replace(tzinfo=timezone.utc)
            if datetime.now(timezone.utc) >= end_date:
                return "EXPIRED"
        return self.status.value
