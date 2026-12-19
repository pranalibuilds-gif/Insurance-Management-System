from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import Claim, Customer, Policy, User
from app.models.enums import (
    ClaimAssignmentStatus,
    ClaimReviewStatus,
    PolicyStatus,
    UserRole,
)
from app.services.audit_service import AuditService
from app.services.notification_service import NotificationService
from app.services.policy_service import get_remaining_coverage_map
from app.utils.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnprocessableEntityError,
)
from app.utils.pagination import PaginationResult, paginate_query


def _utc_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _is_terminal(status: ClaimReviewStatus) -> bool:
    return status in (
        ClaimReviewStatus.APPROVED,
        ClaimReviewStatus.PARTIALLY_APPROVED,
        ClaimReviewStatus.REJECTED,
    )


def _require_active_user(actor_user: User) -> None:
    if not actor_user.is_active:
        raise ForbiddenError("This account is inactive.")


def _assert_claim_access(claim: Claim, actor_user: User) -> None:
    if actor_user.role is UserRole.ADMIN:
        return
    customer = claim.policy.customer
    if actor_user.role is UserRole.CUSTOMER:
        if customer.user_id == actor_user.id:
            return
    elif actor_user.role is UserRole.AGENT:
        if (
            customer.assigned_agent_id == actor_user.id
            or claim.assigned_agent_id == actor_user.id
        ):
            return
    raise NotFoundError("Claim not found.")


class ClaimService:
    @staticmethod
    def submit_claim(data: dict, actor_user: User) -> Claim:
        _require_active_user(actor_user)
        if actor_user.role is not UserRole.CUSTOMER:
            raise ForbiddenError("Only customers may submit claims.")
        customer = db.session.execute(
            select(Customer).where(Customer.user_id == actor_user.id)
        ).scalar_one_or_none()
        if customer is None:
            raise NotFoundError("Customer profile not found.")

        try:
            policy = db.session.execute(
                select(Policy)
                .where(Policy.id == data["policy_id"])
                .with_for_update()
            ).scalar_one_or_none()
            if policy is None or policy.customer_id != customer.id:
                raise NotFoundError("Policy not found.")
            if policy.start_date is None or policy.end_date is None:
                raise UnprocessableEntityError(
                    "Claims require a policy with active coverage dates."
                )

            incident_at = _utc_datetime(data["incident_at"])
            start_date = _utc_datetime(policy.start_date)
            effective_end = _utc_datetime(policy.end_date)
            if policy.status is PolicyStatus.CANCELLED:
                if policy.cancelled_at is None:
                    raise UnprocessableEntityError(
                        "The cancelled policy has no effective end date."
                    )
                effective_end = min(
                    effective_end, _utc_datetime(policy.cancelled_at)
                )
            if not start_date <= incident_at < effective_end:
                raise UnprocessableEntityError(
                    "The incident must occur within the policy's effective coverage window."
                )

            remaining = get_remaining_coverage_map([policy])[policy.id]
            if remaining <= Decimal("0.00"):
                raise UnprocessableEntityError(
                    "The policy has no remaining coverage."
                )

            assigned_agent_id = customer.assigned_agent_id
            claim = Claim(
                policy_id=policy.id,
                incident_at=incident_at,
                claimed_amount=data["claimed_amount"],
                reason=data["reason"].strip(),
                assignment_status=(
                    ClaimAssignmentStatus.ASSIGNED
                    if assigned_agent_id is not None
                    else ClaimAssignmentStatus.UNASSIGNED
                ),
                assigned_agent_id=assigned_agent_id,
                review_status=ClaimReviewStatus.SUBMITTED,
            )
            db.session.add(claim)
            db.session.flush()
            AuditService.log(
                action="CLAIM_SUBMITTED",
                entity_type="Claim",
                entity_id=claim.id,
                changes={
                    "claim_number": claim.claim_number,
                    "policy_id": str(policy.id),
                    "incident_at": incident_at.isoformat(),
                    "claimed_amount": str(claim.claimed_amount),
                    "assignment_status": claim.assignment_status.value,
                    "assigned_agent_id": (
                        str(assigned_agent_id)
                        if assigned_agent_id is not None
                        else None
                    ),
                },
                actor_user=actor_user,
            )
            if assigned_agent_id is not None:
                NotificationService.notify(
                    assigned_agent_id,
                    "CLAIM_SUBMITTED",
                    "Claim submitted",
                    f"Claim {claim.claim_number} was submitted for review.",
                    "Claim",
                    claim.id,
                )
            else:
                admin_ids = db.session.execute(
                    select(User.id).where(
                        User.role == UserRole.ADMIN,
                        User.is_active.is_(True),
                    )
                ).scalars()
                for admin_id in admin_ids:
                    NotificationService.notify(
                        admin_id,
                        "CLAIM_SUBMITTED",
                        "Unassigned claim submitted",
                        f"Claim {claim.claim_number} needs assignment.",
                        "Claim",
                        claim.id,
                    )
            db.session.commit()
            return claim
        except IntegrityError as error:
            db.session.rollback()
            raise ConflictError("The claim could not be submitted.") from error
        except Exception:
            db.session.rollback()
            raise

    @staticmethod
    def list_claims(
        filters: dict, actor_user: User
    ) -> PaginationResult[Claim]:
        _require_active_user(actor_user)
        statement = (
            select(Claim)
            .join(Claim.policy)
            .join(Policy.customer)
            .options(
                selectinload(Claim.policy).selectinload(Policy.customer)
            )
        )
        if actor_user.role is UserRole.CUSTOMER:
            statement = statement.where(Customer.user_id == actor_user.id)
        elif actor_user.role is UserRole.AGENT:
            statement = statement.where(
                or_(
                    Customer.assigned_agent_id == actor_user.id,
                    Claim.assigned_agent_id == actor_user.id,
                )
            )
        elif actor_user.role is not UserRole.ADMIN:
            raise ForbiddenError("Authenticated user access is required.")

        if filters.get("assignment_status") is not None:
            statement = statement.where(
                Claim.assignment_status
                == ClaimAssignmentStatus(filters["assignment_status"])
            )
        if filters.get("review_status") is not None:
            statement = statement.where(
                Claim.review_status
                == ClaimReviewStatus(filters["review_status"])
            )
        if filters.get("assigned_agent_id") is not None:
            statement = statement.where(
                Claim.assigned_agent_id == filters["assigned_agent_id"]
            )
        if filters.get("policy_id") is not None:
            statement = statement.where(Claim.policy_id == filters["policy_id"])

        statement = statement.order_by(Claim.created_at.desc(), Claim.id)
        return paginate_query(statement, filters["page"], filters["per_page"])

    @staticmethod
    def get_claim(claim_id: UUID, actor_user: User) -> Claim:
        _require_active_user(actor_user)
        claim = db.session.execute(
            select(Claim).where(Claim.id == claim_id)
        ).scalar_one_or_none()
        if claim is None:
            raise NotFoundError("Claim not found.")
        _assert_claim_access(claim, actor_user)
        return claim

    @staticmethod
    def is_reassigned_claim(claim: Claim, actor_user: User) -> bool:
        return (
            actor_user.role is UserRole.AGENT
            and claim.assigned_agent_id == actor_user.id
            and claim.policy.customer.assigned_agent_id != actor_user.id
        )

    @staticmethod
    def reassign_claim(
        claim_id: UUID, assigned_agent_id: UUID, actor_user: User
    ) -> Claim:
        _require_active_user(actor_user)
        if actor_user.role is not UserRole.ADMIN:
            raise ForbiddenError("Only administrators may reassign claims.")
        try:
            claim = db.session.execute(
                select(Claim)
                .where(Claim.id == claim_id)
                .with_for_update()
            ).scalar_one_or_none()
            if claim is None:
                raise NotFoundError("Claim not found.")
            if _is_terminal(claim.review_status):
                raise ConflictError("Resolved claims cannot be reassigned.")

            agent = db.session.execute(
                select(User).where(User.id == assigned_agent_id)
            ).scalar_one_or_none()
            if (
                agent is None
                or not agent.is_active
                or agent.role is not UserRole.AGENT
            ):
                raise UnprocessableEntityError(
                    "assigned_agent_id must identify an active Agent."
                )

            previous_agent_id = claim.assigned_agent_id
            claim.assigned_agent_id = agent.id
            claim.assignment_status = ClaimAssignmentStatus.ASSIGNED
            db.session.flush()
            AuditService.log(
                action="CLAIM_REASSIGNED",
                entity_type="Claim",
                entity_id=claim.id,
                changes={
                    "assigned_agent_id": {
                        "before": (
                            str(previous_agent_id)
                            if previous_agent_id is not None
                            else None
                        ),
                        "after": str(agent.id),
                    },
                    "assignment_status": ClaimAssignmentStatus.ASSIGNED.value,
                },
                actor_user=actor_user,
            )
            if previous_agent_id != agent.id:
                NotificationService.notify(
                    agent.id,
                    "CLAIM_REASSIGNED",
                    "Claim assigned to you",
                    f"Claim {claim.claim_number} was assigned to you.",
                    "Claim",
                    claim.id,
                )
            db.session.commit()
            return claim
        except IntegrityError as error:
            db.session.rollback()
            raise ConflictError("The claim could not be reassigned.") from error
        except Exception:
            db.session.rollback()
            raise

    @staticmethod
    def adjudicate_claim(
        claim_id: UUID, data: dict, actor_user: User
    ) -> Claim:
        _require_active_user(actor_user)
        if actor_user.role not in (UserRole.ADMIN, UserRole.AGENT):
            raise ForbiddenError("Only administrators or agents may adjudicate claims.")
        try:
            claim = db.session.execute(
                select(Claim)
                .where(Claim.id == claim_id)
                .with_for_update()
            ).scalar_one_or_none()
            if claim is None:
                raise NotFoundError("Claim not found.")
            _assert_claim_access(claim, actor_user)

            policy = db.session.execute(
                select(Policy)
                .where(Policy.id == claim.policy_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()
            if policy is None:
                raise NotFoundError("Policy not found.")

            try:
                new_status = ClaimReviewStatus(data["review_status"])
            except ValueError as error:
                raise UnprocessableEntityError(
                    "The requested claim review status is invalid."
                ) from error
            approved_amount = data.get("approved_amount")
            reviewer_remarks = data.get("reviewer_remarks")
            if _is_terminal(claim.review_status):
                raise ConflictError("Resolved claims cannot be adjudicated again.")
            previous_review_status = claim.review_status

            if new_status is ClaimReviewStatus.UNDER_REVIEW:
                if claim.review_status is not ClaimReviewStatus.SUBMITTED:
                    raise ConflictError(
                        "Only submitted claims can move to under review."
                    )
                if approved_amount is not None or (
                    reviewer_remarks is not None and reviewer_remarks.strip()
                ):
                    raise UnprocessableEntityError(
                        "Under-review claims cannot include a decision amount or remarks."
                    )
                claim.review_status = ClaimReviewStatus.UNDER_REVIEW
                claim.approved_amount = None
                claim.reviewer_remarks = None
                claim.resolved_at = None
            else:
                if claim.review_status is not ClaimReviewStatus.UNDER_REVIEW:
                    raise ConflictError(
                        "A claim must be under review before a decision is recorded."
                    )
                if (
                    not isinstance(reviewer_remarks, str)
                    or not reviewer_remarks.strip()
                ):
                    raise UnprocessableEntityError(
                        "Non-empty reviewer_remarks are required for a final decision."
                    )

                remaining = get_remaining_coverage_map([policy])[policy.id]
                if new_status is ClaimReviewStatus.APPROVED:
                    if approved_amount is None:
                        approved_amount = claim.claimed_amount
                    if approved_amount != claim.claimed_amount:
                        raise UnprocessableEntityError(
                            "An approved claim amount must equal the claimed amount."
                        )
                    if approved_amount > remaining:
                        raise UnprocessableEntityError(
                            "The claimed amount exceeds the policy's remaining coverage."
                        )
                elif new_status is ClaimReviewStatus.PARTIALLY_APPROVED:
                    if (
                        approved_amount is None
                        or approved_amount <= Decimal("0.00")
                        or approved_amount
                        > min(claim.claimed_amount, remaining)
                    ):
                        raise UnprocessableEntityError(
                            "A partial approval must be positive and no greater than the claim or remaining coverage."
                        )
                elif new_status is ClaimReviewStatus.REJECTED:
                    if approved_amount not in (None, Decimal("0.00")):
                        raise UnprocessableEntityError(
                            "Rejected claims must have an approved amount of zero."
                        )
                    approved_amount = Decimal("0.00")

                claim.review_status = new_status
                claim.approved_amount = approved_amount
                claim.reviewer_remarks = reviewer_remarks.strip()
                claim.resolved_at = datetime.now(timezone.utc)

            db.session.flush()
            AuditService.log(
                action="CLAIM_ADJUDICATED",
                entity_type="Claim",
                entity_id=claim.id,
                changes={
                    "review_status": new_status.value,
                    "approved_amount": (
                        str(claim.approved_amount)
                        if claim.approved_amount is not None
                        else None
                    ),
                    "reviewer_remarks": claim.reviewer_remarks,
                    "resolved_at": (
                        claim.resolved_at.isoformat()
                        if claim.resolved_at is not None
                        else None
                    ),
                },
                actor_user=actor_user,
            )
            if (
                _is_terminal(new_status)
                and new_status is not previous_review_status
            ):
                NotificationService.notify(
                    claim.policy.customer.user_id,
                    "CLAIM_ADJUDICATED",
                    "Claim decision recorded",
                    f"Claim {claim.claim_number} has been adjudicated.",
                    "Claim",
                    claim.id,
                )
            db.session.commit()
            return claim
        except IntegrityError as error:
            db.session.rollback()
            raise ConflictError("The claim decision conflicts with current state.") from error
        except Exception:
            db.session.rollback()
            raise
