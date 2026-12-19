from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Customer, Policy, PremiumPayment, User
from app.models.enums import PaymentStatus, PolicyStatus
from app.services.audit_service import AuditService
from app.services.notification_service import NotificationService
from app.services.policy_service import get_accessible_policy
from app.utils.errors import (
    ConflictError,
    NotFoundError,
    UnprocessableEntityError,
)
from app.utils.pagination import PaginationResult, paginate_query


class PaymentService:
    @staticmethod
    def execute_mock_payment(
        policy_id: UUID, outcome: str, actor_user: User
    ) -> PremiumPayment:
        if outcome not in ("SUCCESS", "FAILED"):
            raise UnprocessableEntityError("Mock outcome must be SUCCESS or FAILED.")
        try:
            policy = get_accessible_policy(policy_id, actor_user, lock=True)
            if policy.status is not PolicyStatus.PENDING_PAYMENT:
                raise ConflictError(
                    "Payments are only accepted for pending policies."
                )

            payment_time = datetime.now(timezone.utc)
            payment = PremiumPayment(
                policy_id=policy.id,
                transaction_ref=f"MOCK-{uuid4().hex.upper()}",
                amount=policy.premium_amount,
                payment_status=(
                    PaymentStatus.PAID
                    if outcome == "SUCCESS"
                    else PaymentStatus.FAILED
                ),
                payment_date=payment_time,
                initiated_by_user_id=actor_user.id,
            )
            db.session.add(payment)
            if outcome == "SUCCESS":
                policy.status = PolicyStatus.ACTIVE
                policy.start_date = payment_time
                policy.end_date = payment_time + timedelta(
                    days=policy.duration_days
                )
            db.session.flush()
            AuditService.log(
                action=(
                    "PREMIUM_PAYMENT_SUCCEEDED"
                    if outcome == "SUCCESS"
                    else "PREMIUM_PAYMENT_FAILED"
                ),
                entity_type="PremiumPayment",
                entity_id=payment.id,
                changes={
                    "policy_id": str(policy.id),
                    "transaction_ref": payment.transaction_ref,
                    "amount": str(payment.amount),
                    "payment_status": payment.payment_status.value,
                    "policy_status": policy.status.value,
                },
                actor_user=actor_user,
            )
            customer_user_id = policy.customer.user_id
            if outcome == "SUCCESS":
                NotificationService.notify(
                    customer_user_id,
                    "PAYMENT_PAID",
                    "Payment received",
                    f"Payment {payment.transaction_ref} was received.",
                    "PremiumPayment",
                    payment.id,
                )
                NotificationService.notify(
                    customer_user_id,
                    "POLICY_ACTIVATED",
                    "Policy activated",
                    f"Policy {policy.policy_number} is now active.",
                    "Policy",
                    policy.id,
                )
            else:
                NotificationService.notify(
                    customer_user_id,
                    "PAYMENT_FAILED",
                    "Payment failed",
                    f"Payment attempt {payment.transaction_ref} failed.",
                    "PremiumPayment",
                    payment.id,
                )
            db.session.commit()
            return payment
        except IntegrityError as error:
            db.session.rollback()
            raise ConflictError(
                "A successful payment has already been recorded for this policy."
            ) from error
        except Exception:
            db.session.rollback()
            raise

    @staticmethod
    def list_policy_payments(
        policy_id: UUID, page: int, per_page: int, actor_user: User
    ) -> PaginationResult[PremiumPayment]:
        get_accessible_policy(policy_id, actor_user)
        statement = (
            select(PremiumPayment)
            .where(PremiumPayment.policy_id == policy_id)
            .order_by(
                PremiumPayment.payment_date.desc(), PremiumPayment.id.desc()
            )
        )
        return paginate_query(statement, page, per_page)

    @staticmethod
    def get_receipt(
        payment_id: UUID, actor_user: User
    ) -> dict[str, object]:
        payment, policy, customer = PaymentService.get_receipt_records(
            payment_id, actor_user
        )
        return {
            "transaction_ref": payment.transaction_ref,
            "amount": payment.amount,
            "currency": "INR",
            "payment_date": payment.payment_date,
            "policy_number": policy.policy_number,
            "policy_type": policy.policy_type.value,
            "customer_name": customer.name,
            "customer_email": customer.email,
        }

    @staticmethod
    def get_receipt_records(
        payment_id: UUID, actor_user: User
    ) -> tuple[PremiumPayment, Policy, Customer]:
        payment = db.session.execute(
            select(PremiumPayment).where(PremiumPayment.id == payment_id)
        ).scalar_one_or_none()
        if payment is None:
            raise NotFoundError("Paid payment receipt not found.")
        get_accessible_policy(payment.policy_id, actor_user)
        if payment.payment_status is not PaymentStatus.PAID:
            raise NotFoundError("Paid payment receipt not found.")
        policy = db.session.get(Policy, payment.policy_id)
        if policy is None:
            raise NotFoundError("Paid payment receipt not found.")
        customer = policy.customer
        return payment, policy, customer
