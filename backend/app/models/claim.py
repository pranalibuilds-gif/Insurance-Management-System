from __future__ import annotations

from datetime import datetime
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
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db
from app.models.base import CreatedAt, UUIDPrimaryKey
from app.models.enums import ClaimAssignmentStatus, ClaimReviewStatus

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.policy import Policy
    from app.models.user import User


def _claim_number() -> str:
    return f"CLM-{uuid4().hex[:12].upper()}"


class Claim(UUIDPrimaryKey, CreatedAt, db.Model):
    __tablename__ = "claims"
    __table_args__ = (
        CheckConstraint("claimed_amount > 0", name="positive_claimed_amount"),
        CheckConstraint(
            "(review_status IN ('SUBMITTED', 'UNDER_REVIEW') "
            "AND approved_amount IS NULL) OR "
            "(review_status = 'APPROVED' AND approved_amount = claimed_amount) OR "
            "(review_status = 'PARTIALLY_APPROVED' AND approved_amount > 0 "
            "AND approved_amount <= claimed_amount) OR "
            "(review_status = 'REJECTED' AND approved_amount = 0)",
            name="decision_amounts",
        ),
        CheckConstraint(
            "(assignment_status = 'UNASSIGNED' AND assigned_agent_id IS NULL) OR "
            "(assignment_status = 'ASSIGNED' AND assigned_agent_id IS NOT NULL)",
            name="assignment_consistency",
        ),
        CheckConstraint(
            "(review_status IN ('SUBMITTED', 'UNDER_REVIEW') AND resolved_at IS NULL "
            "AND reviewer_remarks IS NULL) OR "
            "(review_status IN ('APPROVED', 'PARTIALLY_APPROVED', 'REJECTED') "
            "AND resolved_at IS NOT NULL AND length(trim(reviewer_remarks)) > 0)",
            name="resolution_fields",
        ),
        Index("ix_claims_assigned_agent_review", "assigned_agent_id", "review_status"),
        Index("ix_claims_policy_review", "policy_id", "review_status"),
        Index("ix_claims_incident_at", "incident_at"),
    )

    claim_number: Mapped[str] = mapped_column(
        String(24), nullable=False, unique=True, default=_claim_number
    )
    policy_id: Mapped[UUID] = mapped_column(
        ForeignKey("policies.id", ondelete="RESTRICT"), nullable=False
    )
    assigned_agent_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT")
    )
    incident_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    claimed_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    approved_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    assignment_status: Mapped[ClaimAssignmentStatus] = mapped_column(
        Enum(
            ClaimAssignmentStatus,
            name="claim_assignment_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        ),
        nullable=False,
    )
    review_status: Mapped[ClaimReviewStatus] = mapped_column(
        Enum(
            ClaimReviewStatus,
            name="claim_review_status",
            native_enum=False,
            create_constraint=True,
            values_callable=lambda members: [member.value for member in members],
        ),
        nullable=False,
        default=ClaimReviewStatus.SUBMITTED,
        server_default=ClaimReviewStatus.SUBMITTED.value,
    )
    reviewer_remarks: Mapped[str | None] = mapped_column(Text)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    policy: Mapped[Policy] = relationship("Policy", back_populates="claims")
    assigned_agent: Mapped[User | None] = relationship(
        "User", back_populates="assigned_claims", foreign_keys=[assigned_agent_id]
    )
    documents: Mapped[list[Document]] = relationship(
        "Document", back_populates="claim"
    )
