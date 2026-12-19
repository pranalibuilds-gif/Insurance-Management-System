from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Claim, Policy, PolicyEndorsement, User
from app.models.enums import ClaimReviewStatus, PolicyStatus, UserRole
from app.services.audit_service import AuditService
from app.services.notification_service import NotificationService
from app.services.policy_service import ensure_utc, get_accessible_policy
from app.utils.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnprocessableEntityError,
)
from app.utils.pagination import PaginationResult, paginate_query


def _require_admin(actor_user: User) -> None:
    if not actor_user.is_active or actor_user.role is not UserRole.ADMIN:
        raise ForbiddenError("Administrator access is required.")


class EndorsementService:
    @staticmethod
    def create_endorsement(
        policy_id: UUID, data: dict, actor_user: User
    ) -> PolicyEndorsement:
        _require_admin(actor_user)
        try:
            policy = db.session.execute(
                select(Policy)
                .where(Policy.id == policy_id)
                .with_for_update()
                .execution_options(populate_existing=True)
            ).scalar_one_or_none()
            if policy is None:
                raise NotFoundError("Policy not found.")

            now = datetime.now(timezone.utc)
            if (
                policy.status is not PolicyStatus.ACTIVE
                or policy.end_date is None
                or now >= ensure_utc(policy.end_date)
            ):
                raise ConflictError(
                    "Only active, unexpired policies can be endorsed."
                )
            if policy.start_date is None:
                raise ConflictError("The active policy has no start date.")

            new_coverage = data.get(
                "new_coverage_amount", policy.coverage_amount
            )
            new_duration_days = data.get("new_duration_days")
            new_end_date = data.get("new_end_date")

            if new_coverage == policy.coverage_amount and (
                new_duration_days is None
                and new_end_date is None
            ):
                raise UnprocessableEntityError(
                    "The endorsement does not change any policy terms."
                )

            if new_duration_days is not None:
                if new_duration_days <= policy.duration_days:
                    raise UnprocessableEntityError(
                        "new_duration_days must extend the current policy term."
                    )
                try:
                    effective_end = ensure_utc(policy.start_date) + timedelta(
                        days=new_duration_days
                    )
                except OverflowError as error:
                    raise UnprocessableEntityError(
                        "new_duration_days exceeds the supported date range."
                    ) from error
                if effective_end <= ensure_utc(policy.end_date):
                    raise UnprocessableEntityError(
                        "The requested duration does not extend the current end date."
                    )
                resulting_duration = new_duration_days
            elif new_end_date is not None:
                effective_end = ensure_utc(new_end_date)
                if effective_end <= ensure_utc(policy.end_date):
                    raise UnprocessableEntityError(
                        "new_end_date must extend the current policy term."
                    )
                elapsed_days = (
                    effective_end - ensure_utc(policy.start_date)
                ).days
                resulting_duration = max(policy.duration_days, elapsed_days)
            else:
                effective_end = ensure_utc(policy.end_date)
                resulting_duration = policy.duration_days

            if new_coverage < policy.coverage_amount:
                approved_exposure = db.session.execute(
                    select(
                        func.coalesce(
                            func.sum(Claim.approved_amount), Decimal("0.00")
                        )
                    ).where(
                        Claim.policy_id == policy.id,
                        Claim.review_status.in_(
                            (
                                ClaimReviewStatus.APPROVED,
                                ClaimReviewStatus.PARTIALLY_APPROVED,
                            )
                        ),
                    )
                ).scalar_one()
                if new_coverage < approved_exposure:
                    raise ConflictError(
                        "Coverage cannot be reduced below approved claim exposure."
                    )

            previous_terms = {
                "coverage_amount": str(policy.coverage_amount),
                "end_date": ensure_utc(policy.end_date).isoformat(),
                "duration_days": policy.duration_days,
            }
            new_terms = {
                "coverage_amount": str(new_coverage),
                "end_date": effective_end.isoformat(),
                "duration_days": resulting_duration,
            }
            coverage_changed = new_coverage != policy.coverage_amount
            duration_changed = (
                effective_end != ensure_utc(policy.end_date)
                or resulting_duration != policy.duration_days
            )
            if coverage_changed and duration_changed:
                endorsement_type = "COMBINED"
            elif coverage_changed:
                endorsement_type = "COVERAGE_CHANGE"
            else:
                endorsement_type = "DURATION_EXTENSION"

            effective_at = datetime.now(timezone.utc)
            endorsement = PolicyEndorsement(
                endorsement_number=(
                    f"END-{effective_at:%Y%m%d}-{uuid4().hex[:8].upper()}"
                ),
                policy_id=policy.id,
                endorsement_type=endorsement_type,
                previous_terms=previous_terms,
                new_terms=new_terms,
                reason=data["reason"],
                effective_at=effective_at,
                created_by_user_id=actor_user.id,
            )
            policy.coverage_amount = new_coverage
            policy.end_date = effective_end
            policy.duration_days = resulting_duration
            db.session.add(endorsement)
            db.session.flush()
            AuditService.log(
                action="POLICY_ENDORSED",
                entity_type="PolicyEndorsement",
                entity_id=endorsement.id,
                changes={
                    "endorsement_number": endorsement.endorsement_number,
                    "policy_id": str(policy.id),
                    "endorsement_type": endorsement_type,
                    "previous_terms": previous_terms,
                    "new_terms": new_terms,
                    "reason": data["reason"],
                },
                actor_user=actor_user,
            )
            NotificationService.notify(
                policy.customer.user_id,
                "POLICY_ENDORSED",
                "Policy endorsed",
                f"Policy {policy.policy_number} was updated by endorsement.",
                "PolicyEndorsement",
                endorsement.id,
            )
            if policy.customer.assigned_agent_id is not None:
                NotificationService.notify(
                    policy.customer.assigned_agent_id,
                    "POLICY_ENDORSED",
                    "Portfolio policy endorsed",
                    f"Policy {policy.policy_number} was updated by endorsement.",
                    "PolicyEndorsement",
                    endorsement.id,
                )
            db.session.commit()
            return endorsement
        except IntegrityError as error:
            db.session.rollback()
            raise ConflictError(
                "The endorsement conflicts with existing policy data."
            ) from error
        except Exception:
            db.session.rollback()
            raise

    @staticmethod
    def list_endorsements(
        policy_id: UUID,
        page: int,
        per_page: int,
        actor_user: User,
    ) -> PaginationResult[PolicyEndorsement]:
        get_accessible_policy(policy_id, actor_user)
        statement = (
            select(PolicyEndorsement)
            .where(PolicyEndorsement.policy_id == policy_id)
            .order_by(
                PolicyEndorsement.effective_at.desc(),
                PolicyEndorsement.created_at.desc(),
                PolicyEndorsement.id,
            )
        )
        return paginate_query(statement, page, per_page)
