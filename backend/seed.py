import os
import secrets
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from dotenv import load_dotenv
from sqlalchemy import select

from app import create_app
from app.extensions import db
from app.models import (
    Claim,
    Customer,
    Policy,
    PolicyProduct,
    PolicyProductVersion,
    PremiumPayment,
    User,
)
from app.models.enums import (
    ClaimAssignmentStatus,
    ClaimReviewStatus,
    KycStatus,
    PaymentStatus,
    PolicyStatus,
    PolicyType,
    UserRole,
)
from app.services.audit_service import AuditService
from app.utils.security import hash_password

_DEMO_USERS = {
    "admin": ("Demo Administrator", "admin@insurance.local", UserRole.ADMIN),
    "agent_a": ("Demo Agent A", "agent-a@insurance.local", UserRole.AGENT),
    "agent_b": ("Demo Agent B", "agent-b@insurance.local", UserRole.AGENT),
    "customer_a": (
        "Aarav Sharma",
        "aarav@insurance.local",
        UserRole.CUSTOMER,
    ),
    "customer_b": (
        "Diya Patel",
        "diya@insurance.local",
        UserRole.CUSTOMER,
    ),
}
_PASSWORD_ENV = {
    "admin": "SEED_ADMIN_PASSWORD",
    "agent_a": "SEED_AGENT_A_PASSWORD",
    "agent_b": "SEED_AGENT_B_PASSWORD",
    "customer_a": "SEED_CUSTOMER_A_PASSWORD",
    "customer_b": "SEED_CUSTOMER_B_PASSWORD",
}


def _ensure_user(key: str, admin: User | None) -> tuple[User, str | None]:
    name, email, role = _DEMO_USERS[key]
    user = db.session.execute(
        select(User).where(User.email == email)
    ).scalar_one_or_none()
    if user is not None:
        if user.role is not role:
            raise RuntimeError(
                f"The demo account {email} already exists with a different role."
            )
        return user, None

    configured_password = os.getenv(_PASSWORD_ENV[key])
    password = configured_password or secrets.token_urlsafe(20)
    user = User(
        name=name,
        email=email,
        password_hash=hash_password(password),
        role=role,
    )
    db.session.add(user)
    db.session.flush()
    AuditService.log(
        action="DEMO_SEED_CREATED",
        entity_type="User",
        entity_id=user.id,
        changes={"email": email, "role": role.value},
        actor_user=admin,
    )
    return user, password if configured_password is None else None


def _ensure_customer(
    user: User, assigned_agent: User, kyc_status: KycStatus, admin: User
) -> Customer:
    customer = db.session.execute(
        select(Customer).where(Customer.email == user.email)
    ).scalar_one_or_none()
    if customer is None:
        customer = Customer(
            user_id=user.id,
            assigned_agent_id=assigned_agent.id,
            name=user.name,
            email=user.email,
            kyc_status=kyc_status,
        )
        db.session.add(customer)
        db.session.flush()
        AuditService.log(
            action="DEMO_SEED_CREATED",
            entity_type="Customer",
            entity_id=customer.id,
            changes={
                "email": customer.email,
                "assigned_agent_id": str(assigned_agent.id),
                "kyc_status": kyc_status.value,
            },
            actor_user=admin,
        )
        return customer

    if customer.user_id not in (None, user.id):
        raise RuntimeError(
            f"The demo customer profile {user.email} is linked to another account."
        )
    customer.user_id = user.id
    customer.assigned_agent_id = assigned_agent.id
    customer.name = user.name
    customer.kyc_status = kyc_status
    customer.activation_code_hash = None
    customer.activation_expires_at = None
    return customer


def _ensure_product(
    code: str,
    name: str,
    policy_type: PolicyType,
    coverage: str,
    premium: str,
    duration_days: int,
    admin: User,
) -> PolicyProduct:
    product = db.session.execute(
        select(PolicyProduct).where(PolicyProduct.code == code)
    ).scalar_one_or_none()
    if product is not None:
        return product
    product = PolicyProduct(
        code=code,
        name=name,
        policy_type=policy_type,
        description=f"Development demo {policy_type.value.lower()} plan (INR).",
        coverage_amount=Decimal(coverage),
        base_premium=Decimal(premium),
        duration_days=duration_days,
        is_active=True,
    )
    db.session.add(product)
    db.session.flush()
    db.session.add(
        PolicyProductVersion(
            product_id=product.id,
            version_number=1,
            policy_type=product.policy_type,
            coverage_amount=product.coverage_amount,
            base_premium=product.base_premium,
            duration_days=product.duration_days,
            is_current=True,
            created_by_user_id=admin.id,
        )
    )
    AuditService.log(
        action="DEMO_SEED_CREATED",
        entity_type="PolicyProduct",
        entity_id=product.id,
        changes={
            "code": code,
            "policy_type": policy_type.value,
            "coverage_amount": coverage,
            "base_premium": premium,
        },
        actor_user=admin,
    )
    return product


def _ensure_policy(
    number: str,
    customer: Customer,
    product: PolicyProduct,
    status: PolicyStatus,
    now: datetime,
    admin: User,
) -> Policy:
    policy = db.session.execute(
        select(Policy).where(Policy.policy_number == number)
    ).scalar_one_or_none()
    if policy is not None:
        return policy

    product_version = db.session.execute(
        select(PolicyProductVersion).where(
            PolicyProductVersion.product_id == product.id,
            PolicyProductVersion.is_current.is_(True),
        )
    ).scalar_one_or_none()
    if product_version is None:
        raise RuntimeError(f"Product {product.code} has no current version.")

    values = {
        "customer_id": customer.id,
        "product_id": product.id,
        "product_version_id": product_version.id,
        "policy_type": product_version.policy_type,
        "coverage_amount": product_version.coverage_amount,
        "premium_amount": product_version.base_premium,
        "duration_days": product_version.duration_days,
        "status": status,
    }
    if status is PolicyStatus.ACTIVE:
        if number == "POL-DEMO-ACTIVE-001":
            values["start_date"] = now - timedelta(days=30)
            values["end_date"] = now + timedelta(days=product.duration_days - 30)
        else:
            values["start_date"] = now - timedelta(
                days=product.duration_days * 2
            )
            values["end_date"] = values["start_date"] + timedelta(
                days=product.duration_days
            )
    elif status is PolicyStatus.CANCELLED:
        values["start_date"] = now - timedelta(days=60)
        values["end_date"] = now + timedelta(days=product.duration_days - 60)
        values["cancelled_at"] = now - timedelta(days=5)

    policy = Policy(policy_number=number, **values)
    db.session.add(policy)
    db.session.flush()
    AuditService.log(
        action="DEMO_SEED_CREATED",
        entity_type="Policy",
        entity_id=policy.id,
        changes={
            "policy_number": number,
            "status": status.value,
            "customer_id": str(customer.id),
        },
        actor_user=admin,
    )
    return policy


def _ensure_payment(
    reference: str,
    policy: Policy,
    actor: User,
    status: PaymentStatus,
    amount: Decimal,
    payment_date: datetime,
    admin: User,
) -> PremiumPayment:
    payment = db.session.execute(
        select(PremiumPayment).where(
            PremiumPayment.transaction_ref == reference
        )
    ).scalar_one_or_none()
    if payment is not None:
        return payment
    payment = PremiumPayment(
        policy_id=policy.id,
        transaction_ref=reference,
        amount=amount,
        payment_status=status,
        payment_date=payment_date,
        initiated_by_user_id=actor.id,
    )
    db.session.add(payment)
    db.session.flush()
    AuditService.log(
        action="DEMO_SEED_CREATED",
        entity_type="PremiumPayment",
        entity_id=payment.id,
        changes={
            "transaction_ref": reference,
            "payment_status": status.value,
            "amount": str(amount),
        },
        actor_user=admin,
    )
    return payment


def _ensure_claim(
    number: str,
    policy: Policy,
    agent: User,
    status: ClaimReviewStatus,
    claimed_amount: Decimal,
    approved_amount: Decimal | None,
    incident_at: datetime,
    admin: User,
) -> Claim:
    claim = db.session.execute(
        select(Claim).where(Claim.claim_number == number)
    ).scalar_one_or_none()
    if claim is not None:
        return claim
    resolved = status in (
        ClaimReviewStatus.APPROVED,
        ClaimReviewStatus.PARTIALLY_APPROVED,
        ClaimReviewStatus.REJECTED,
    )
    claim = Claim(
        claim_number=number,
        policy_id=policy.id,
        assigned_agent_id=agent.id,
        incident_at=incident_at,
        claimed_amount=claimed_amount,
        approved_amount=approved_amount,
        reason="Development demo medical expense.",
        assignment_status=ClaimAssignmentStatus.ASSIGNED,
        review_status=status,
        reviewer_remarks="Demo partial approval." if resolved else None,
        resolved_at=incident_at + timedelta(days=1) if resolved else None,
    )
    db.session.add(claim)
    db.session.flush()
    AuditService.log(
        action="DEMO_SEED_CREATED",
        entity_type="Claim",
        entity_id=claim.id,
        changes={
            "claim_number": number,
            "review_status": status.value,
            "claimed_amount": str(claimed_amount),
            "approved_amount": (
                str(approved_amount) if approved_amount is not None else None
            ),
        },
        actor_user=admin,
    )
    return claim


def seed_demo_data() -> dict[str, str]:
    load_dotenv()
    if os.getenv("FLASK_CONFIG", "development").strip().lower() == "production":
        raise RuntimeError("The demo seed script cannot run in production.")

    os.environ.setdefault("SECRET_KEY", secrets.token_urlsafe(32))
    os.environ.setdefault("JWT_SECRET_KEY", secrets.token_urlsafe(32))
    for variable in _PASSWORD_ENV.values():
        password = os.getenv(variable)
        if password is not None and len(password) < 8:
            raise ValueError(f"{variable} must contain at least 8 characters.")

    app = create_app()
    generated_credentials: dict[str, str] = {}
    with app.app_context():
        try:
            admin, generated = _ensure_user("admin", None)
            if generated:
                generated_credentials["admin"] = generated
            agent_a, generated = _ensure_user("agent_a", admin)
            if generated:
                generated_credentials["agent_a"] = generated
            agent_b, generated = _ensure_user("agent_b", admin)
            if generated:
                generated_credentials["agent_b"] = generated
            customer_user_a, generated = _ensure_user("customer_a", admin)
            if generated:
                generated_credentials["customer_a"] = generated
            customer_user_b, generated = _ensure_user("customer_b", admin)
            if generated:
                generated_credentials["customer_b"] = generated

            customer_a = _ensure_customer(
                customer_user_a, agent_a, KycStatus.VERIFIED, admin
            )
            customer_b = _ensure_customer(
                customer_user_b, agent_b, KycStatus.PENDING, admin
            )
            health = _ensure_product(
                "DEMO-HEALTH",
                "Swasthya Secure",
                PolicyType.HEALTH,
                "500000.00",
                "12000.00",
                365,
                admin,
            )
            auto = _ensure_product(
                "DEMO-AUTO",
                "Suraksha Motor",
                PolicyType.AUTO,
                "800000.00",
                "24000.00",
                365,
                admin,
            )
            life = _ensure_product(
                "DEMO-LIFE",
                "Jeevan Cover",
                PolicyType.LIFE,
                "2000000.00",
                "18000.00",
                365,
                admin,
            )

            now = datetime.now(timezone.utc)
            active_policy = _ensure_policy(
                "POL-DEMO-ACTIVE-001",
                customer_a,
                health,
                PolicyStatus.ACTIVE,
                now,
                admin,
            )
            expired_policy = _ensure_policy(
                "POL-DEMO-EXPIRED-001",
                customer_a,
                auto,
                PolicyStatus.ACTIVE,
                now,
                admin,
            )
            pending_policy = _ensure_policy(
                "POL-DEMO-PENDING-001",
                customer_b,
                life,
                PolicyStatus.PENDING_PAYMENT,
                now,
                admin,
            )
            _ensure_policy(
                "POL-DEMO-CANCELLED-001",
                customer_b,
                health,
                PolicyStatus.CANCELLED,
                now,
                admin,
            )

            _ensure_payment(
                "PAY-DEMO-PAID-001",
                active_policy,
                customer_user_a,
                PaymentStatus.PAID,
                Decimal("12000.00"),
                now - timedelta(days=5),
                admin,
            )
            _ensure_payment(
                "PAY-DEMO-FAILED-001",
                active_policy,
                customer_user_a,
                PaymentStatus.FAILED,
                Decimal("12000.00"),
                now - timedelta(days=4),
                admin,
            )
            _ensure_payment(
                "PAY-DEMO-PAID-002",
                expired_policy,
                customer_user_a,
                PaymentStatus.PAID,
                Decimal("24000.00"),
                now - timedelta(days=270),
                admin,
            )
            _ensure_payment(
                "PAY-DEMO-FAILED-002",
                pending_policy,
                customer_user_b,
                PaymentStatus.FAILED,
                Decimal("18000.00"),
                now - timedelta(days=1),
                admin,
            )

            _ensure_claim(
                "CLM-DEMO-OPEN-001",
                active_policy,
                agent_a,
                ClaimReviewStatus.SUBMITTED,
                Decimal("25000.00"),
                None,
                now - timedelta(days=7),
                admin,
            )
            _ensure_claim(
                "CLM-DEMO-PARTIAL-001",
                active_policy,
                agent_a,
                ClaimReviewStatus.PARTIALLY_APPROVED,
                Decimal("40000.00"),
                Decimal("20000.00"),
                now - timedelta(days=20),
                admin,
            )
            db.session.commit()
        except Exception:
            db.session.rollback()
            raise

    return generated_credentials


def main() -> None:
    credentials = seed_demo_data()
    print("Development demo data is ready.")
    if credentials:
        print("Temporary passwords for newly created demo accounts:")
        for key, password in credentials.items():
            print(f"  {_DEMO_USERS[key][1]}: {password}")
        print("Store these locally; they are not saved in the database in plaintext.")
    else:
        print(
            "No new temporary passwords were generated. Existing account "
            "passwords were not changed; use saved credentials or configure "
            "the relevant SEED_*_PASSWORD before first seeding."
        )


if __name__ == "__main__":
    main()
