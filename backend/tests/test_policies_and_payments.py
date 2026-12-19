from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from app.extensions import db
from app.models import (
    Claim,
    Customer,
    Policy,
    PolicyProduct,
    PolicyProductVersion,
    User,
)
from app.models.enums import (
    ClaimAssignmentStatus,
    ClaimReviewStatus,
    KycStatus,
    PolicyStatus,
    PolicyType,
    UserRole,
)
from app.services.policy_service import get_effective_status
from app.utils.security import hash_password

_PASSWORD = "phase4-password"


def _create_user(name, email, role):
    user = User(
        name=name,
        email=email,
        password_hash=hash_password(_PASSWORD),
        role=role,
    )
    db.session.add(user)
    db.session.flush()
    return user


def _create_portfolio(kyc_status=KycStatus.VERIFIED):
    agent = _create_user("Agent One", "agent-one@phase4.test", UserRole.AGENT)
    other_agent = _create_user(
        "Agent Two", "agent-two@phase4.test", UserRole.AGENT
    )
    admin = _create_user("Administrator", "admin@phase4.test", UserRole.ADMIN)
    customer_user = _create_user(
        "Policy Customer", "customer@phase4.test", UserRole.CUSTOMER
    )
    customer = Customer(
        user_id=customer_user.id,
        assigned_agent_id=agent.id,
        name=customer_user.name,
        email=customer_user.email,
        kyc_status=kyc_status,
    )
    product = PolicyProduct(
        code="HEALTH-P4",
        name="Health Plan",
        policy_type=PolicyType.HEALTH,
        description="Phase 4 test plan",
        coverage_amount=Decimal("500000.00"),
        base_premium=Decimal("12000.00"),
        duration_days=365,
        is_active=True,
    )
    db.session.add_all([customer, product])
    db.session.commit()
    version = PolicyProductVersion(
        product_id=product.id,
        version_number=1,
        policy_type=product.policy_type,
        coverage_amount=product.coverage_amount,
        base_premium=product.base_premium,
        duration_days=product.duration_days,
        is_current=True,
    )
    db.session.add(version)
    db.session.commit()
    return agent, other_agent, admin, customer_user, customer, product


def _login(client, email):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": _PASSWORD},
    )
    assert response.status_code == 200, response.json
    return {"Authorization": f"Bearer {response.json['data']['access_token']}"}


def _issue(client, headers, customer, product, **overrides):
    payload = {"customer_id": str(customer.id), "product_id": str(product.id)}
    payload.update(overrides)
    return client.post("/api/v1/policies", headers=headers, json=payload)


def test_policy_issuance_requires_verified_kyc_and_snapshots_product_terms(client):
    agent, _, _, _, customer, product = _create_portfolio(KycStatus.PENDING)
    agent_headers = _login(client, agent.email)

    blocked = _issue(client, agent_headers, customer, product)
    assert blocked.status_code == 422

    customer.kyc_status = KycStatus.VERIFIED
    db.session.commit()
    issued = _issue(client, agent_headers, customer, product)
    assert issued.status_code == 201, issued.json
    policy_id = issued.json["data"]["id"]
    assert issued.json["data"]["status"] == "PENDING_PAYMENT"
    assert issued.json["data"]["effective_status"] == "PENDING_PAYMENT"

    product.coverage_amount = Decimal("700000.00")
    product.base_premium = Decimal("18000.00")
    db.session.commit()
    fetched = client.get(
        f"/api/v1/policies/{policy_id}", headers=agent_headers
    )
    assert fetched.status_code == 200
    assert fetched.json["data"]["coverage_amount"] == "500000.00"
    assert fetched.json["data"]["premium_amount"] == "12000.00"


def test_only_admin_can_override_terms_and_override_requires_reason(client):
    agent, _, admin, _, customer, product = _create_portfolio()
    agent_headers = _login(client, agent.email)
    admin_headers = _login(client, admin.email)

    forbidden = _issue(
        client,
        agent_headers,
        customer,
        product,
        coverage_amount="600000.00",
        override_notes="Approved exception",
    )
    assert forbidden.status_code == 403

    no_reason = _issue(
        client,
        admin_headers,
        customer,
        product,
        premium_amount="13000.00",
    )
    assert no_reason.status_code == 422

    overridden = _issue(
        client,
        admin_headers,
        customer,
        product,
        coverage_amount="600000.00",
        override_notes="Approved exception",
    )
    assert overridden.status_code == 201, overridden.json
    assert overridden.json["data"]["coverage_amount"] == "600000.00"
    assert overridden.json["data"]["override_notes"] == "Approved exception"


def test_policy_response_subtracts_approved_claim_amounts_from_coverage(client):
    agent, _, _, _, customer, product = _create_portfolio()
    headers = _login(client, agent.email)
    issued = _issue(client, headers, customer, product)
    policy_id = issued.json["data"]["id"]
    policy = db.session.get(Policy, UUID(policy_id))
    policy.status = PolicyStatus.ACTIVE
    policy.start_date = datetime.now(timezone.utc) - timedelta(days=10)
    policy.end_date = datetime.now(timezone.utc) + timedelta(days=355)
    now = datetime.now(timezone.utc)
    db.session.add_all(
        [
            Claim(
                policy_id=policy.id,
                incident_at=now - timedelta(days=5),
                claimed_amount=Decimal("1000.00"),
                approved_amount=Decimal("500.00"),
                reason="Partial approval",
                assignment_status=ClaimAssignmentStatus.UNASSIGNED,
                review_status=ClaimReviewStatus.PARTIALLY_APPROVED,
                reviewer_remarks="Approved in part",
                resolved_at=now,
            ),
            Claim(
                policy_id=policy.id,
                incident_at=now - timedelta(days=2),
                claimed_amount=Decimal("2000.00"),
                approved_amount=Decimal("2000.00"),
                reason="Full approval",
                assignment_status=ClaimAssignmentStatus.UNASSIGNED,
                review_status=ClaimReviewStatus.APPROVED,
                reviewer_remarks="Approved",
                resolved_at=now,
            ),
        ]
    )
    db.session.commit()

    response = client.get(
        f"/api/v1/policies/{policy_id}", headers=headers
    )
    assert response.status_code == 200
    assert response.json["data"]["remaining_coverage"] == "497500.00"


def test_payment_failure_retry_success_activation_and_receipt_permissions(client):
    agent, other_agent, _, customer_user, customer, product = _create_portfolio()
    agent_headers = _login(client, agent.email)
    customer_headers = _login(client, customer_user.email)
    other_headers = _login(client, other_agent.email)
    issued = _issue(client, agent_headers, customer, product)
    assert issued.status_code == 201
    policy_id = issued.json["data"]["id"]

    failed = client.post(
        f"/api/v1/payments/policies/{policy_id}/execute",
        headers=customer_headers,
        json={"outcome": "FAILED"},
    )
    assert failed.status_code == 201
    assert failed.json["data"]["payment_status"] == "FAILED"
    assert client.get(
        f"/api/v1/payments/{failed.json['data']['id']}/receipt",
        headers=customer_headers,
    ).status_code == 404

    succeeded = client.post(
        f"/api/v1/payments/policies/{policy_id}/execute",
        headers=customer_headers,
        json={"outcome": "SUCCESS"},
    )
    assert succeeded.status_code == 201, succeeded.json
    payment_id = succeeded.json["data"]["id"]
    policy = db.session.get(Policy, UUID(policy_id))
    assert policy.status is PolicyStatus.ACTIVE
    assert policy.start_date is not None
    assert policy.end_date - policy.start_date == timedelta(days=365)

    duplicate = client.post(
        f"/api/v1/payments/policies/{policy_id}/execute",
        headers=customer_headers,
        json={"outcome": "SUCCESS"},
    )
    assert duplicate.status_code == 409
    receipt = client.get(
        f"/api/v1/payments/{payment_id}/receipt", headers=customer_headers
    )
    assert receipt.status_code == 200
    assert receipt.json["data"]["currency"] == "INR"
    assert receipt.json["data"]["policy_number"] == policy.policy_number
    assert client.get(
        f"/api/v1/payments/{payment_id}/receipt", headers=other_headers
    ).status_code == 404

    attempts = client.get(
        f"/api/v1/payments/policies/{policy_id}", headers=customer_headers
    )
    assert attempts.status_code == 200
    assert attempts.json["meta"]["total"] == 2


def test_pending_policy_can_be_cancelled_and_cannot_be_paid(client):
    agent, _, _, customer_user, customer, product = _create_portfolio()
    agent_headers = _login(client, agent.email)
    customer_headers = _login(client, customer_user.email)
    issued = _issue(client, agent_headers, customer, product)
    policy_id = issued.json["data"]["id"]

    cancelled = client.post(
        f"/api/v1/policies/{policy_id}/cancel",
        headers=agent_headers,
        json={"cancellation_reason": "Customer changed their mind"},
    )
    assert cancelled.status_code == 200, cancelled.json
    assert cancelled.json["data"]["status"] == "CANCELLED"
    assert cancelled.json["data"]["start_date"] is None

    payment = client.post(
        f"/api/v1/payments/policies/{policy_id}/execute",
        headers=customer_headers,
        json={"outcome": "SUCCESS"},
    )
    assert payment.status_code == 409


def test_expired_policy_renews_once_without_mutating_previous_record(client):
    agent, _, _, customer_user, customer, product = _create_portfolio()
    agent_headers = _login(client, agent.email)
    customer_headers = _login(client, customer_user.email)
    issued = _issue(client, agent_headers, customer, product)
    policy_id = issued.json["data"]["id"]
    policy = db.session.get(Policy, UUID(policy_id))
    policy.status = PolicyStatus.ACTIVE
    policy.start_date = datetime.now(timezone.utc) - timedelta(days=500)
    policy.end_date = datetime.now(timezone.utc) - timedelta(days=135)
    db.session.commit()
    original_end_date = policy.end_date
    expired = client.get(
        "/api/v1/policies?effective_status=EXPIRED",
        headers=agent_headers,
    )
    assert expired.status_code == 200
    assert any(item["id"] == policy_id for item in expired.json["data"])

    renewal = client.post(
        f"/api/v1/policies/{policy_id}/renew", headers=customer_headers
    )
    assert renewal.status_code == 201, renewal.json
    assert renewal.json["data"]["status"] == "PENDING_PAYMENT"
    assert renewal.json["data"]["renewed_from_policy_id"] == policy_id
    assert policy.end_date == original_end_date

    duplicate = client.post(
        f"/api/v1/policies/{policy_id}/renew", headers=customer_headers
    )
    assert duplicate.status_code == 409


def test_agent_cannot_read_another_agents_policy(client):
    agent, other_agent, _, _, customer, product = _create_portfolio()
    issued = _issue(client, _login(client, agent.email), customer, product)
    policy_id = issued.json["data"]["id"]

    response = client.get(
        f"/api/v1/policies/{policy_id}",
        headers=_login(client, other_agent.email),
    )
    assert response.status_code == 404


def test_effective_status_uses_expiry_boundary_and_accepts_naive_utc():
    now = datetime(2026, 11, 23, tzinfo=timezone.utc)
    policy = Policy(status=PolicyStatus.ACTIVE, end_date=now.replace(tzinfo=None))
    assert get_effective_status(policy, now) == "EXPIRED"
    assert get_effective_status(
        policy, now - timedelta(microseconds=1)
    ) == "ACTIVE"
