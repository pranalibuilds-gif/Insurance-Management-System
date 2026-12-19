from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import CreatedAt, UUIDPrimaryKey

if TYPE_CHECKING:
    from app.models.policy import Policy
    from app.models.user import User


TERMS_TYPE = db.JSON().with_variant(JSONB(), "postgresql")


class PolicyEndorsement(UUIDPrimaryKey, CreatedAt, db.Model):
    __tablename__ = "policy_endorsements"
    __table_args__ = (
        CheckConstraint(
            "endorsement_type IN "
            "('COVERAGE_CHANGE', 'DURATION_EXTENSION', 'COMBINED')",
            name="valid_endorsement_type",
        ),
        CheckConstraint("length(trim(reason)) > 0", name="non_empty_reason"),
        Index("ix_policy_endorsements_policy_id", "policy_id"),
        Index(
            "uq_policy_endorsements_endorsement_number",
            "endorsement_number",
            unique=True,
        ),
    )

    endorsement_number: Mapped[str] = mapped_column(String(32), nullable=False)
    policy_id: Mapped[UUID] = mapped_column(
        ForeignKey("policies.id", ondelete="RESTRICT"), nullable=False
    )
    endorsement_type: Mapped[str] = mapped_column(String(32), nullable=False)
    previous_terms: Mapped[dict] = mapped_column(TERMS_TYPE, nullable=False)
    new_terms: Mapped[dict] = mapped_column(TERMS_TYPE, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    effective_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    created_by_user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )

    policy: Mapped[Policy] = relationship("Policy")
    created_by: Mapped[User] = relationship("User")
