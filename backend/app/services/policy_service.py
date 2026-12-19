from datetime import datetime, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.extensions import db
from app.models import (
    Claim,
    Customer,
    Policy,
    PolicyEndorsement,
    PolicyProduct,
    PolicyProductVersion,
    User,
)
from app.models.enums import (
    ClaimReviewStatus,
    KycStatus,
    PolicyStatus,
    PolicyType,
    UserRole,
)
from app.services.audit_service import AuditService
from app.services.notification_service import NotificationService
from app.utils.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnprocessableEntityError,
)
from app.utils.pagination import PaginationResult, paginate_query


def ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def get_effective_status(
    policy: Policy, now_utc: datetime | None = None
) -> str:
    if policy.status is PolicyStatus.ACTIVE and policy.end_date is not None:
        now = ensure_utc(now_utc or datetime.now(timezone.utc))
        end_date = ensure_utc(policy.end_date)
        if now >= end_date:
            return "EXPIRED"
    return policy.status.value


def _require_policy_reader(actor_user: User) -> None:
    if not actor_user.is_active or actor_user.role not in (
        UserRole.ADMIN,
        UserRole.AGENT,
        UserRole.CUSTOMER,
    ):
        raise ForbiddenError("Authenticated user access is required.")


def _require_staff(actor_user: User) -> None:
    if not actor_user.is_active or actor_user.role not in (
        UserRole.ADMIN,
        UserRole.AGENT,
    ):
        raise ForbiddenError("Administrator or agent access is required.")


def _assert_policy_access(policy: Policy, actor_user: User) -> None:
    if actor_user.role is UserRole.ADMIN:
        return
    customer = policy.customer
    if actor_user.role is UserRole.AGENT:
        if customer.assigned_agent_id == actor_user.id:
            return
    elif actor_user.role is UserRole.CUSTOMER:
        if customer.user_id == actor_user.id:
            return
    raise NotFoundError("Policy not found.")


def get_accessible_policy(
    policy_id: UUID, actor_user: User, lock: bool = False
) -> Policy:
    _require_policy_reader(actor_user)
    statement = select(Policy).where(Policy.id == policy_id)
    if lock:
        statement = statement.with_for_update()
    policy = db.session.execute(statement).scalar_one_or_none()
    if policy is None:
        raise NotFoundError("Policy not found.")
    _assert_policy_access(policy, actor_user)
    return policy


def get_remaining_coverage_map(
    policies: list[Policy],
) -> dict[UUID, Decimal]:
    if not policies:
        return {}
    policy_ids = [policy.id for policy in policies]
    totals = db.session.execute(
        select(
            Claim.policy_id,
            func.coalesce(func.sum(Claim.approved_amount), Decimal("0.00")),
        )
        .where(
            Claim.policy_id.in_(policy_ids),
            Claim.review_status.in_(
                [
                    ClaimReviewStatus.APPROVED,
                    ClaimReviewStatus.PARTIALLY_APPROVED,
                ]
            ),
        )
        .group_by(Claim.policy_id)
    ).all()
    claimed_by_policy = {policy_id: amount for policy_id, amount in totals}
    return {
        policy.id: policy.coverage_amount
        - claimed_by_policy.get(policy.id, Decimal("0.00"))
        for policy in policies
    }


class PolicyService:
    @staticmethod
    def get_policy_certificate_data(
        policy_id: UUID, actor_user: User
    ) -> tuple[Policy, PolicyProductVersion, Customer, list[PolicyEndorsement]]:
        policy = get_accessible_policy(policy_id, actor_user)
        if policy.status is PolicyStatus.PENDING_PAYMENT:
            raise ConflictError(
                "A certificate is unavailable before the policy is activated."
            )
        endorsements = db.session.execute(
            select(PolicyEndorsement)
            .where(PolicyEndorsement.policy_id == policy.id)
            .order_by(
                PolicyEndorsement.effective_at,
                PolicyEndorsement.created_at,
                PolicyEndorsement.id,
            )
        ).scalars().all()
        return (
            policy,
            policy.product_version,
            policy.customer,
            endorsements,
        )

    @staticmethod
    def issue_policy(data: dict, actor_user: User) -> Policy:
        _require_staff(actor_user)
        try:
            customer = db.session.execute(
                select(Customer).where(Customer.id == data["customer_id"])
            ).scalar_one_or_none()
            if customer is None:
                raise NotFoundError("Customer not found.")
            if (
                actor_user.role is UserRole.AGENT
                and customer.assigned_agent_id != actor_user.id
            ):
                raise NotFoundError("Customer not found.")
            if customer.kyc_status is not KycStatus.VERIFIED:
                raise UnprocessableEntityError(
                    "Customer KYC must be verified before policy issuance."
                )

            product = db.session.execute(
                select(PolicyProduct)
                .where(PolicyProduct.id == data["product_id"])
                .with_for_update()
            ).scalar_one_or_none()
            if product is None or not product.is_active:
                raise NotFoundError("Active policy product not found.")
            product_version = db.session.execute(
                select(PolicyProductVersion).where(
                    PolicyProductVersion.product_id == product.id,
                    PolicyProductVersion.is_current.is_(True),
                )
            ).scalar_one_or_none()
            if product_version is None:
                raise ConflictError("The policy product has no current version.")

            override_fields = {
                field: data[field]
                for field in ("coverage_amount", "premium_amount", "duration_days")
                if data.get(field) is not None
            }
            if override_fields and actor_user.role is not UserRole.ADMIN:
                raise ForbiddenError("Only administrators may override policy terms.")
            override_notes = data.get("override_notes")
            if override_fields and (
                not isinstance(override_notes, str) or not override_notes.strip()
            ):
                raise UnprocessableEntityError(
                    "Non-empty override_notes are required when overriding terms."
                )
            if not override_fields and override_notes and override_notes.strip():
                raise UnprocessableEntityError(
                    "override_notes may only be supplied with a term override."
                )

            policy = Policy(
                customer_id=customer.id,
                product_id=product.id,
                product_version_id=product_version.id,
                policy_type=product_version.policy_type,
                coverage_amount=override_fields.get(
                    "coverage_amount", product_version.coverage_amount
                ),
                premium_amount=override_fields.get(
                    "premium_amount", product_version.base_premium
                ),
                duration_days=override_fields.get(
                    "duration_days", product_version.duration_days
                ),
                override_notes=override_notes.strip() if override_fields else None,
                status=PolicyStatus.PENDING_PAYMENT,
            )
            db.session.add(policy)
            db.session.flush()
            AuditService.log(
                action="POLICY_ISSUED",
                entity_type="Policy",
                entity_id=policy.id,
                changes={
                    "policy_number": policy.policy_number,
                    "customer_id": str(customer.id),
                    "product_id": str(product.id),
                    "product_version_id": str(product_version.id),
                    "product_version_number": product_version.version_number,
                    "coverage_amount": str(policy.coverage_amount),
                    "premium_amount": str(policy.premium_amount),
                    "duration_days": policy.duration_days,
                    "override_notes": policy.override_notes,
                    "status": policy.status.value,
                },
                actor_user=actor_user,
            )
            NotificationService.notify(
                customer.user_id,
                "POLICY_ISSUED",
                "Policy issued",
                f"Policy {policy.policy_number} was issued and is awaiting payment.",
                "Policy",
                policy.id,
            )
            db.session.commit()
            return policy
        except IntegrityError as error:
            db.session.rollback()
            raise ConflictError("The policy could not be issued due to a data conflict.") from error
        except Exception:
            db.session.rollback()
            raise

    @staticmethod
    def list_policies(
        filters: dict, actor_user: User
    ) -> PaginationResult[Policy]:
        _require_policy_reader(actor_user)
        statement = (
            select(Policy)
            .options(selectinload(Policy.product_version))
            .join(Policy.customer)
        )
        if actor_user.role is UserRole.AGENT:
            statement = statement.where(
                Customer.assigned_agent_id == actor_user.id
            )
        elif actor_user.role is UserRole.CUSTOMER:
            statement = statement.where(Customer.user_id == actor_user.id)

        if filters.get("customer_id") is not None:
            statement = statement.where(
                Policy.customer_id == filters["customer_id"]
            )
        if filters.get("policy_type"):
            statement = statement.where(
                Policy.policy_type == PolicyType(filters["policy_type"])
            )
        effective_status = filters.get("effective_status")
        now = datetime.now(timezone.utc)
        if effective_status == "EXPIRED":
            statement = statement.where(
                Policy.status == PolicyStatus.ACTIVE,
                Policy.end_date <= now,
            )
        elif effective_status == PolicyStatus.ACTIVE.value:
            statement = statement.where(
                Policy.status == PolicyStatus.ACTIVE,
                Policy.end_date > now,
            )
        elif effective_status:
            statement = statement.where(Policy.status == PolicyStatus(effective_status))

        statement = statement.order_by(Policy.created_at.desc(), Policy.id)
        return paginate_query(statement, filters["page"], filters["per_page"])

    @staticmethod
    def get_policy(policy_id: UUID, actor_user: User) -> Policy:
        return get_accessible_policy(policy_id, actor_user)

    @staticmethod
    def cancel_policy(
        policy_id: UUID, reason: str, actor_user: User
    ) -> Policy:
        _require_staff(actor_user)
        try:
            policy = get_accessible_policy(policy_id, actor_user, lock=True)
            effective_status = get_effective_status(policy)
            if effective_status in ("EXPIRED", PolicyStatus.CANCELLED.value):
                raise ConflictError("Expired or cancelled policies cannot be cancelled.")
            if policy.status not in (
                PolicyStatus.PENDING_PAYMENT,
                PolicyStatus.ACTIVE,
            ):
                raise ConflictError("This policy cannot be cancelled.")
            cancelled_at = datetime.now(timezone.utc)
            policy.status = PolicyStatus.CANCELLED
            policy.cancelled_at = cancelled_at
            db.session.flush()
            AuditService.log(
                action="POLICY_CANCELLED",
                entity_type="Policy",
                entity_id=policy.id,
                changes={
                    "status": PolicyStatus.CANCELLED.value,
                    "cancelled_at": cancelled_at.isoformat(),
                    "reason": reason.strip(),
                },
                actor_user=actor_user,
            )
            NotificationService.notify(
                policy.customer.user_id,
                "POLICY_CANCELLED",
                "Policy cancelled",
                f"Policy {policy.policy_number} was cancelled.",
                "Policy",
                policy.id,
            )
            if (
                actor_user.role is UserRole.ADMIN
                and policy.customer.assigned_agent_id is not None
            ):
                NotificationService.notify(
                    policy.customer.assigned_agent_id,
                    "POLICY_CANCELLED",
                    "Portfolio policy cancelled",
                    f"Policy {policy.policy_number} was cancelled.",
                    "Policy",
                    policy.id,
                )
            db.session.commit()
            return policy
        except Exception:
            db.session.rollback()
            raise

    @staticmethod
    def renew_policy(policy_id: UUID, actor_user: User) -> Policy:
        _require_policy_reader(actor_user)
        try:
            prior_policy = get_accessible_policy(policy_id, actor_user, lock=True)
            now = datetime.now(timezone.utc)
            if (
                prior_policy.status is not PolicyStatus.ACTIVE
                or prior_policy.end_date is None
                or now < ensure_utc(prior_policy.end_date)
            ):
                raise ConflictError(
                    "Only an expired, active policy can be renewed."
                )

            existing_renewal = db.session.execute(
                select(Policy.id).where(
                    Policy.renewed_from_policy_id == prior_policy.id
                )
            ).first()
            if existing_renewal:
                raise ConflictError("This policy has already been renewed.")

            product = db.session.execute(
                select(PolicyProduct)
                .where(PolicyProduct.id == prior_policy.product_id)
                .with_for_update()
            ).scalar_one_or_none()
            if product is None or not product.is_active:
                raise ConflictError(
                    "The policy product is inactive and cannot be renewed."
                )
            product_version = db.session.execute(
                select(PolicyProductVersion).where(
                    PolicyProductVersion.product_id == product.id,
                    PolicyProductVersion.is_current.is_(True),
                )
            ).scalar_one_or_none()
            if product_version is None:
                raise ConflictError("The policy product has no current version.")

            renewal = Policy(
                customer_id=prior_policy.customer_id,
                product_id=product.id,
                product_version_id=product_version.id,
                renewed_from_policy_id=prior_policy.id,
                policy_type=product_version.policy_type,
                coverage_amount=product_version.coverage_amount,
                premium_amount=product_version.base_premium,
                duration_days=product_version.duration_days,
                status=PolicyStatus.PENDING_PAYMENT,
            )
            db.session.add(renewal)
            db.session.flush()
            AuditService.log(
                action="POLICY_RENEWAL_ISSUED",
                entity_type="Policy",
                entity_id=renewal.id,
                changes={
                    "policy_number": renewal.policy_number,
                    "renewed_from_policy_id": str(prior_policy.id),
                    "product_version_id": str(product_version.id),
                    "product_version_number": product_version.version_number,
                    "coverage_amount": str(renewal.coverage_amount),
                    "premium_amount": str(renewal.premium_amount),
                    "duration_days": renewal.duration_days,
                },
                actor_user=actor_user,
            )
            db.session.commit()
            return renewal
        except IntegrityError as error:
            db.session.rollback()
            raise ConflictError("This policy has already been renewed.") from error
        except Exception:
            db.session.rollback()
            raise
