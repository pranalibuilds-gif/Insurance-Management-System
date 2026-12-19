from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Numeric,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import UUIDPrimaryKey
from app.models.enums import PolicyType

if TYPE_CHECKING:
    from app.models.policy import Policy
    from app.models.product import PolicyProduct
    from app.models.user import User


class PolicyProductVersion(UUIDPrimaryKey, db.Model):
    __tablename__ = "policy_product_versions"
    __table_args__ = (
        CheckConstraint("version_number > 0", name="positive_version_number"),
        CheckConstraint("coverage_amount > 0", name="positive_coverage"),
        CheckConstraint("base_premium > 0", name="positive_premium"),
        CheckConstraint("duration_days > 0", name="positive_duration"),
        Index(
            "uq_policy_product_versions_current",
            "product_id",
            unique=True,
            postgresql_where=text("is_current = true"),
            sqlite_where=text("is_current = 1"),
        ),
        Index(
            "uq_policy_product_versions_product_version",
            "product_id",
            "version_number",
            unique=True,
        ),
    )

    product_id: Mapped[UUID] = mapped_column(
        ForeignKey("policy_products.id", ondelete="RESTRICT"), nullable=False
    )
    version_number: Mapped[int] = mapped_column(nullable=False)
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
    base_premium: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    duration_days: Mapped[int] = mapped_column(nullable=False)
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=db.true()
    )
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    product: Mapped[PolicyProduct] = relationship(
        "PolicyProduct", back_populates="versions"
    )
    policies: Mapped[list[Policy]] = relationship(
        "Policy", back_populates="product_version"
    )
    created_by: Mapped[User | None] = relationship("User")
