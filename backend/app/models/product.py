from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Enum, Index, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import CreatedAt, UUIDPrimaryKey
from app.models.enums import PolicyType

if TYPE_CHECKING:
    from app.models.policy import Policy
    from app.models.product_version import PolicyProductVersion


class PolicyProduct(UUIDPrimaryKey, CreatedAt, db.Model):
    __tablename__ = "policy_products"
    __table_args__ = (
        CheckConstraint("coverage_amount > 0", name="positive_coverage"),
        CheckConstraint("base_premium > 0", name="positive_premium"),
        CheckConstraint("duration_days > 0", name="positive_duration"),
        Index("ix_policy_products_active_type", "is_active", "policy_type"),
    )

    code: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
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
    description: Mapped[str | None] = mapped_column(Text)
    coverage_amount: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False
    )
    base_premium: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    duration_days: Mapped[int] = mapped_column(nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=db.true()
    )

    policies: Mapped[list[Policy]] = relationship(
        "Policy", back_populates="product"
    )
    versions: Mapped[list[PolicyProductVersion]] = relationship(
        "PolicyProductVersion", back_populates="product", order_by="PolicyProductVersion.version_number"
    )
