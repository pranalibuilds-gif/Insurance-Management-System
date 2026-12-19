from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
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
    PaymentStatus,
    PolicyStatus,
    PolicyType,
    UserRole,
)
from sqlalchemy.exc import IntegrityError


def _policy_fixture():
    agent = User(
        name="Agent",
        email="agent@example.test",
        password_hash="hashed",
        role=UserRole.AGENT,
    )
    customer = Customer(name="Customer", email="customer@example.test")
    product = PolicyProduct(
        code="HEALTH-01",
        name="Health Plan",
        policy_type=PolicyType.HEALTH,
        coverage_amount=Decimal("1000.00"),
        base_premium=Decimal("100.00"),
        duration_days=365,
    )
    db.session.add_all([agent, customer, product])
    db.session.flush()
    product_version = PolicyProductVersion(
        product_id=product.id,
        version_number=1,
        policy_type=product.policy_type,
        coverage_amount=product.coverage_amount,
        base_premium=product.base_premium,
        duration_days=product.duration_days,
        is_current=True,
    )
    db.session.add(product_version)
    db.session.flush()
    policy = Policy(
        customer_id=customer.id,
        product_id=product.id,
        product_version_id=product_version.id,
        policy_type=PolicyType.HEALTH,
        coverage_amount=Decimal("1000.00"),
        premium_amount=Decimal("100.00"),
        duration_days=365,
        status=PolicyStatus.ACTIVE,
        start_date=datetime.now(timezone.utc),
        end_date=datetime.now(timezone.utc) + timedelta(days=365),
    )
    db.session.add(policy)
    db.session.flush()
    return agent, policy


def test_all_eleven_tables_are_registered():
    assert set(db.metadata.tables) == {
        "users",
        "customers",
        "policy_products",
        "policies",
        "premium_payments",
        "claims",
        "documents",
        "audit_logs",
        "policy_product_versions",
        "policy_endorsements",
        "notifications",
    }


def test_policy_expiry_is_derived_without_mutating_stored_status():
    policy = Policy(
        status=PolicyStatus.ACTIVE,
        start_date=datetime.now(timezone.utc) - timedelta(days=2),
        end_date=datetime.now(timezone.utc) - timedelta(days=1),
    )

    assert policy.effective_status == "EXPIRED"
    assert policy.status is PolicyStatus.ACTIVE


def test_partial_unique_index_allows_only_one_paid_attempt(app):
    actor, policy = _policy_fixture()
    db.session.add(
        PremiumPayment(
            policy_id=policy.id,
            transaction_ref="TXN-PAID-1",
            amount=Decimal("100.00"),
            payment_status=PaymentStatus.PAID,
            initiated_by_user_id=actor.id,
        )
    )
    db.session.commit()

    db.session.add(
        PremiumPayment(
            policy_id=policy.id,
            transaction_ref="TXN-PAID-2",
            amount=Decimal("100.00"),
            payment_status=PaymentStatus.PAID,
            initiated_by_user_id=actor.id,
        )
    )
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


def test_claim_decision_constraint_rejects_approval_above_claimed_amount(app):
    agent, policy = _policy_fixture()
    claim = Claim(
        policy_id=policy.id,
        assigned_agent_id=agent.id,
        incident_at=datetime.now(timezone.utc),
        claimed_amount=Decimal("100.00"),
        approved_amount=Decimal("101.00"),
        reason="Test claim",
        assignment_status=ClaimAssignmentStatus.ASSIGNED,
        review_status=ClaimReviewStatus.PARTIALLY_APPROVED,
        reviewer_remarks="Invalid partial approval",
        resolved_at=datetime.now(timezone.utc),
    )
    db.session.add(claim)

    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()
