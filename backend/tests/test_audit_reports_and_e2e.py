from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO

import pytest
from app.extensions import db
from app.models import (
    AuditLog,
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
from app.utils.security import hash_password

_PASSWORD = "phase6-password"


def _create_user(name, email, role, password=_PASSWORD):
    user = User(
        name=name,
        email=email,
        password_hash=hash_password(password),
        role=role,
    )
    db.session.add(user)
    db.session.flush()
    return user


def _headers(client, email, password=_PASSWORD):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.json
    return {"Authorization": f"Bearer {response.json['data']['access_token']}"}


def _add_policy(
    customer,
    product,
    *,
    number,
    status,
    start_date=None,
    end_date=None,
    cancelled_at=None,
):
    product_version = db.session.execute(
        db.select(PolicyProductVersion).where(
            PolicyProductVersion.product_id == product.id,
            PolicyProductVersion.is_current.is_(True),
        )
    ).scalar_one()
    policy = Policy(
        policy_number=number,
        customer_id=customer.id,
        product_id=product.id,
        product_version_id=product_version.id,
        policy_type=product.policy_type,
        coverage_amount=product.coverage_amount,
        premium_amount=product.base_premium,
        duration_days=product.duration_days,
        status=status,
        start_date=start_date,
        end_date=end_date,
        cancelled_at=cancelled_at,
    )
    db.session.add(policy)
    db.session.flush()
    return policy


def _add_claim(
    policy,
    assigned_agent,
    *,
    number,
    status,
    claimed_amount,
    approved_amount,
    incident_at,
):
    resolved = status in (
        ClaimReviewStatus.APPROVED,
        ClaimReviewStatus.PARTIALLY_APPROVED,
        ClaimReviewStatus.REJECTED,
    )
    claim = Claim(
        claim_number=number,
        policy_id=policy.id,
        assigned_agent_id=assigned_agent.id,
        incident_at=incident_at,
        claimed_amount=Decimal(claimed_amount),
        approved_amount=(
            Decimal(approved_amount) if approved_amount is not None else None
        ),
        reason="Report test incident",
        assignment_status=ClaimAssignmentStatus.ASSIGNED,
        review_status=status,
        reviewer_remarks="Decision recorded" if resolved else None,
        resolved_at=incident_at + timedelta(hours=1) if resolved else None,
    )
    db.session.add(claim)
    db.session.flush()
    return claim


def _report_world():
    password_hash = hash_password(_PASSWORD)
    admin = User(
        name="Report Admin",
        email="report-admin@phase6.test",
        password_hash=password_hash,
        role=UserRole.ADMIN,
    )
    agent_a = User(
        name="Report Agent A",
        email="report-agent-a@phase6.test",
        password_hash=password_hash,
        role=UserRole.AGENT,
    )
    agent_b = User(
        name="Report Agent B",
        email="report-agent-b@phase6.test",
        password_hash=password_hash,
        role=UserRole.AGENT,
    )
    customer_user_a = User(
        name="Report Customer A",
        email="report-customer-a@phase6.test",
        password_hash=password_hash,
        role=UserRole.CUSTOMER,
    )
    customer_user_b = User(
        name="Report Customer B",
        email="report-customer-b@phase6.test",
        password_hash=password_hash,
        role=UserRole.CUSTOMER,
    )
    db.session.add_all(
        [admin, agent_a, agent_b, customer_user_a, customer_user_b]
    )
    db.session.flush()
    customer_a = Customer(
        user_id=customer_user_a.id,
        assigned_agent_id=agent_a.id,
        name=customer_user_a.name,
        email=customer_user_a.email,
        kyc_status=KycStatus.VERIFIED,
    )
    customer_b = Customer(
        user_id=customer_user_b.id,
        assigned_agent_id=agent_b.id,
        name=customer_user_b.name,
        email=customer_user_b.email,
        kyc_status=KycStatus.VERIFIED,
    )
    product = PolicyProduct(
        code="REPORT-HEALTH",
        name="Report Health",
        policy_type=PolicyType.HEALTH,
        coverage_amount=Decimal("1000000.00"),
        base_premium=Decimal("1000.00"),
        duration_days=365,
        is_active=True,
    )
    db.session.add_all([customer_a, customer_b, product])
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
        )
    )
    db.session.flush()
    now = datetime.now(timezone.utc)
    expired_policy = _add_policy(
        customer_a,
        product,
        number="POL-REPORT-EXPIRED",
        status=PolicyStatus.ACTIVE,
        start_date=now - timedelta(days=730),
        end_date=now - timedelta(days=365),
    )
    pending_policy = _add_policy(
        customer_a,
        product,
        number="POL-REPORT-PENDING",
        status=PolicyStatus.PENDING_PAYMENT,
    )
    active_policy = _add_policy(
        customer_b,
        product,
        number="POL-REPORT-ACTIVE",
        status=PolicyStatus.ACTIVE,
        start_date=now - timedelta(days=10),
        end_date=now + timedelta(days=355),
    )
    cancelled_policy = _add_policy(
        customer_b,
        product,
        number="POL-REPORT-CANCELLED",
        status=PolicyStatus.CANCELLED,
        start_date=now - timedelta(days=60),
        end_date=now + timedelta(days=305),
        cancelled_at=now - timedelta(days=5),
    )

    previous_month = date(now.year, now.month, 1)
    month_index = previous_month.year * 12 + previous_month.month - 2
    previous_month = date(month_index // 12, month_index % 12 + 1, 10)
    db.session.add_all(
        [
            PremiumPayment(
                policy_id=expired_policy.id,
                transaction_ref="PAY-REPORT-CURRENT",
                amount=Decimal("100.00"),
                payment_status=PaymentStatus.PAID,
                payment_date=now,
                initiated_by_user_id=customer_user_a.id,
            ),
            PremiumPayment(
                policy_id=active_policy.id,
                transaction_ref="PAY-REPORT-PREVIOUS",
                amount=Decimal("200.00"),
                payment_status=PaymentStatus.PAID,
                payment_date=datetime(
                    previous_month.year,
                    previous_month.month,
                    10,
                    tzinfo=timezone.utc,
                ),
                initiated_by_user_id=customer_user_b.id,
            ),
            PremiumPayment(
                policy_id=cancelled_policy.id,
                transaction_ref="PAY-REPORT-OLD",
                amount=Decimal("50.00"),
                payment_status=PaymentStatus.PAID,
                payment_date=now - timedelta(days=250),
                initiated_by_user_id=customer_user_b.id,
            ),
            PremiumPayment(
                policy_id=pending_policy.id,
                transaction_ref="PAY-REPORT-FAILED",
                amount=Decimal("900.00"),
                payment_status=PaymentStatus.FAILED,
                payment_date=now,
                initiated_by_user_id=customer_user_a.id,
            ),
        ]
    )

    _add_claim(
        expired_policy,
        agent_a,
        number="CLM-REPORT-APPROVED",
        status=ClaimReviewStatus.APPROVED,
        claimed_amount="200.00",
        approved_amount="200.00",
        incident_at=now - timedelta(days=500),
    )
    _add_claim(
        expired_policy,
        agent_a,
        number="CLM-REPORT-PARTIAL",
        status=ClaimReviewStatus.PARTIALLY_APPROVED,
        claimed_amount="100.00",
        approved_amount="40.00",
        incident_at=now - timedelta(days=490),
    )
    _add_claim(
        expired_policy,
        agent_a,
        number="CLM-REPORT-REJECTED",
        status=ClaimReviewStatus.REJECTED,
        claimed_amount="50.00",
        approved_amount="0.00",
        incident_at=now - timedelta(days=480),
    )
    _add_claim(
        expired_policy,
        agent_a,
        number="CLM-REPORT-OPEN",
        status=ClaimReviewStatus.SUBMITTED,
        claimed_amount="300.00",
        approved_amount=None,
        incident_at=now - timedelta(days=470),
    )
    external_claim = _add_claim(
        active_policy,
        agent_a,
        number="CLM-REPORT-EXTERNAL",
        status=ClaimReviewStatus.UNDER_REVIEW,
        claimed_amount="500.00",
        approved_amount=None,
        incident_at=now - timedelta(days=2),
    )
    db.session.commit()
    return {
        "admin": admin,
        "agent_a": agent_a,
        "agent_b": agent_b,
        "customer_user_a": customer_user_a,
        "customer_a": customer_a,
        "customer_b": customer_b,
        "expired_policy": expired_policy,
        "active_policy": active_policy,
        "external_claim": external_claim,
        "now": now,
        "previous_month": previous_month,
    }


def test_admin_audit_view_filters_paginates_and_redacts(client, app):
    admin = _create_user("Audit Admin", "audit-admin@phase6.test", UserRole.ADMIN)
    agent = _create_user("Audit Agent", "audit-agent@phase6.test", UserRole.AGENT)
    customer_user = _create_user(
        "Audit Customer", "audit-customer@phase6.test", UserRole.CUSTOMER
    )
    customer = Customer(
        user_id=customer_user.id,
        name=customer_user.name,
        email=customer_user.email,
    )
    db.session.add(customer)
    db.session.flush()
    now = datetime.now(timezone.utc)
    audit = AuditLog(
        actor_user_id=admin.id,
        actor_role=admin.role.value,
        action="LEGACY_AUDIT",
        entity_type="Customer",
        entity_id=customer.id,
        changes={
            "password_hash": "legacy-password-value",
            "nested": {
                "activation_code_hash": "legacy-code-value",
                "token": "legacy-token-value",
            },
        },
        created_at=now,
    )
    older = AuditLog(
        actor_user_id=admin.id,
        actor_role=admin.role.value,
        action="OLDER_AUDIT",
        entity_type="Customer",
        entity_id=customer.id,
        changes={},
        created_at=now - timedelta(days=1),
    )
    db.session.add_all([audit, older])
    db.session.commit()

    admin_headers = _headers(client, admin.email)
    agent_headers = _headers(client, agent.email)
    customer_headers = _headers(client, customer_user.email)
    encoded_now = now.isoformat().replace("+00:00", "%2B00:00")
    query = (
        f"?action=LEGACY_AUDIT&entity_type=Customer"
        f"&entity_id={customer.id}&actor_user_id={admin.id}"
        f"&from_date={now.date().isoformat()}&to_date={now.date().isoformat()}"
        f"&start_at={encoded_now}&end_at={encoded_now}"
        "&page=1&per_page=1"
    )
    response = client.get("/api/v1/audit-logs" + query, headers=admin_headers)
    agent_denied = client.get("/api/v1/audit-logs", headers=agent_headers)
    customer_denied = client.get(
        "/api/v1/audit-logs", headers=customer_headers
    )

    assert response.status_code == 200
    assert response.json["data"][0]["id"] == str(audit.id)
    assert response.json["meta"] == {
        "total": 1,
        "page": 1,
        "per_page": 1,
        "pages": 1,
    }
    changes = response.json["data"][0]["changes"]
    assert changes["password_hash"] == "[REDACTED]"
    assert changes["nested"]["activation_code_hash"] == "[REDACTED]"
    assert changes["nested"]["token"] == "[REDACTED]"
    assert agent_denied.status_code == customer_denied.status_code == 403
    assert older.id != audit.id


def test_dashboard_uses_cash_received_and_agent_portfolio_scope(client):
    world = _report_world()
    admin_headers = _headers(client, world["admin"].email)
    agent_headers = _headers(client, world["agent_a"].email)

    admin_response = client.get(
        "/api/v1/reports/dashboard?months=3", headers=admin_headers
    )
    agent_response = client.get(
        "/api/v1/reports/dashboard?months=3", headers=agent_headers
    )

    assert admin_response.status_code == 200, admin_response.json
    admin_data = admin_response.json["data"]
    assert admin_data["total_customers"] == 2
    assert admin_data["policies_by_status"] == {
        "PENDING_PAYMENT": 1,
        "ACTIVE": 1,
        "EXPIRED": 1,
        "CANCELLED": 1,
    }
    assert admin_data["total_cash_collected_inr"] == "350.00"
    assert admin_data["total_claimed_inr"] == "1150.00"
    assert admin_data["total_approved_payout_inr"] == "240.00"
    assert admin_data["claim_payout_ratio_percent"] == "20.87"
    assert admin_data["open_claims_count"] == 2

    monthly = {
        item["month"]: item
        for item in admin_data["monthly_cash_collections"]
    }
    current_month = world["now"].strftime("%Y-%m")
    previous_month = world["previous_month"].strftime("%Y-%m")
    assert monthly[current_month]["collected_amount"] == "100.00"
    assert monthly[current_month]["payment_count"] == 1
    assert monthly[previous_month]["collected_amount"] == "200.00"
    assert monthly[previous_month]["payment_count"] == 1

    outcomes = {
        item["status"]: item for item in admin_data["claim_outcomes"]
    }
    assert outcomes["APPROVED"]["count"] == 1
    assert outcomes["PARTIALLY_APPROVED"]["count"] == 1
    assert outcomes["PARTIALLY_APPROVED"]["claimed_amount"] == "100.00"
    assert outcomes["PARTIALLY_APPROVED"]["approved_amount"] == "40.00"
    assert outcomes["REJECTED"]["count"] == 1
    assert outcomes["OPEN"]["count"] == 2

    assert agent_response.status_code == 200
    agent_data = agent_response.json["data"]
    assert agent_data["total_customers"] == 1
    assert agent_data["policies_by_status"] == {
        "PENDING_PAYMENT": 1,
        "ACTIVE": 0,
        "EXPIRED": 1,
        "CANCELLED": 0,
    }
    assert agent_data["total_cash_collected_inr"] == "100.00"
    assert agent_data["total_claimed_inr"] == "1150.00"
    assert agent_data["open_claims_count"] == 2
    assert agent_data["monthly_cash_collections"][-1]["month"] == current_month


def test_demo_seed_is_production_guarded_and_idempotent(
    app, monkeypatch
):
    import seed

    monkeypatch.setenv("FLASK_CONFIG", "production")
    with pytest.raises(RuntimeError, match="cannot run in production"):
        seed.seed_demo_data()

    monkeypatch.setenv("FLASK_CONFIG", "testing")
    for variable in seed._PASSWORD_ENV.values():
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setattr(seed, "create_app", lambda: app)
    first_credentials = seed.seed_demo_data()
    second_credentials = seed.seed_demo_data()

    assert len(first_credentials) == 5
    assert second_credentials == {}
    assert db.session.scalar(
        db.select(db.func.count(User.id)).where(
            User.email.like("%@insurance.local")
        )
    ) == 5
    assert db.session.scalar(
        db.select(db.func.count(Policy.id)).where(
            Policy.policy_number.like("POL-DEMO-%")
        )
    ) == 4
    assert db.session.scalar(
        db.select(db.func.count(PremiumPayment.id)).where(
            PremiumPayment.transaction_ref.like("PAY-DEMO-%")
        )
    ) == 4


def test_end_to_end_customer_claim_and_reassigned_agent_workflow(
    client, app, tmp_path
):
    app.config["UPLOAD_DIR"] = tmp_path
    admin = _create_user("E2E Admin", "e2e-admin@phase6.test", UserRole.ADMIN)
    agent_a = _create_user("E2E Agent A", "e2e-agent-a@phase6.test", UserRole.AGENT)
    agent_b = _create_user("E2E Agent B", "e2e-agent-b@phase6.test", UserRole.AGENT)
    admin_headers = _headers(client, admin.email)
    agent_a_headers = _headers(client, agent_a.email)

    product = client.post(
        "/api/v1/products",
        headers=admin_headers,
        json={
            "code": "E2E-HEALTH",
            "name": "E2E Health Cover",
            "policy_type": "HEALTH",
            "description": "End-to-end test plan",
            "coverage_amount": "250000.00",
            "base_premium": "7500.00",
            "duration_days": 365,
            "is_active": True,
        },
    )
    assert product.status_code == 201, product.json

    onboarded = client.post(
        "/api/v1/customers",
        headers=agent_a_headers,
        json={
            "name": "E2E Customer",
            "email": "e2e-customer@phase6.test",
            "phone": "555-0177",
            "address": "7 Demo Road",
        },
    )
    assert onboarded.status_code == 201, onboarded.json
    customer_data = onboarded.json["data"]["customer"]
    customer_id = customer_data["id"]
    uploaded_kyc = client.post(
        "/api/v1/documents",
        headers=agent_a_headers,
        data={
            "customer_id": customer_id,
            "document_type": "KYC_ID",
            "file": (
                BytesIO(b"%PDF-1.7\nverified identity"),
                "identity.pdf",
                "application/pdf",
            ),
        },
        content_type="multipart/form-data",
    )
    assert uploaded_kyc.status_code == 201, uploaded_kyc.json
    verified_kyc = client.patch(
        f"/api/v1/documents/{uploaded_kyc.json['data']['id']}/verify",
        headers=agent_a_headers,
        json={
            "verification_status": "VERIFIED",
            "notes": "Demo KYC check",
        },
    )
    customer_verified = client.patch(
        f"/api/v1/customers/{customer_id}",
        headers=agent_a_headers,
        json={"kyc_status": "VERIFIED"},
    )
    assert verified_kyc.status_code == 200
    assert customer_verified.status_code == 200

    activation_code = onboarded.json["data"]["activation_code"]
    activated = client.post(
        "/api/v1/auth/activate",
        json={
            "email": "e2e-customer@phase6.test",
            "activation_code": activation_code,
            "password": "e2e-customer-password",
        },
    )
    assert activated.status_code == 200, activated.json
    customer_headers = {
        "Authorization": (
            f"Bearer {activated.json['data']['access_token']}"
        )
    }

    issued = client.post(
        "/api/v1/policies",
        headers=agent_a_headers,
        json={
            "customer_id": customer_id,
            "product_id": product.json["data"]["id"],
        },
    )
    assert issued.status_code == 201, issued.json
    policy_id = issued.json["data"]["id"]
    failed = client.post(
        f"/api/v1/payments/policies/{policy_id}/execute",
        headers=customer_headers,
        json={"outcome": "FAILED"},
    )
    paid = client.post(
        f"/api/v1/payments/policies/{policy_id}/execute",
        headers=customer_headers,
        json={"outcome": "SUCCESS"},
    )
    assert failed.status_code == 201
    assert paid.status_code == 201
    receipt = client.get(
        f"/api/v1/payments/{paid.json['data']['id']}/receipt",
        headers=customer_headers,
    )
    assert receipt.status_code == 200
    assert receipt.json["data"]["currency"] == "INR"
    assert receipt.json["data"]["amount"] == "7500.00"

    claim = client.post(
        "/api/v1/claims",
        headers=customer_headers,
        json={
            "policy_id": policy_id,
            "incident_at": datetime.now(timezone.utc).isoformat(),
            "claimed_amount": "10000.00",
            "reason": "Hospital expenses",
        },
    )
    assert claim.status_code == 201, claim.json
    claim_id = claim.json["data"]["id"]
    reassigned = client.post(
        f"/api/v1/claims/{claim_id}/reassign",
        headers=admin_headers,
        json={"assigned_agent_id": str(agent_b.id)},
    )
    assert reassigned.status_code == 200
    agent_b_headers = _headers(client, agent_b.email)
    under_review = client.patch(
        f"/api/v1/claims/{claim_id}/adjudicate",
        headers=agent_b_headers,
        json={"review_status": "UNDER_REVIEW"},
    )
    partial_decision = client.patch(
        f"/api/v1/claims/{claim_id}/adjudicate",
        headers=agent_b_headers,
        json={
            "review_status": "PARTIALLY_APPROVED",
            "approved_amount": "4000.00",
            "reviewer_remarks": "Partial amount approved",
        },
    )
    assert under_review.status_code == 200
    assert partial_decision.status_code == 200, partial_decision.json

    summary = client.get(
        "/api/v1/reports/dashboard?months=3", headers=admin_headers
    )
    agent_summary = client.get(
        "/api/v1/reports/dashboard?months=3", headers=agent_b_headers
    )
    audit = client.get(
        f"/api/v1/audit-logs?action=CLAIM_ADJUDICATED&entity_id={claim_id}",
        headers=admin_headers,
    )
    external_claim = client.get(
        f"/api/v1/claims/{claim_id}", headers=agent_b_headers
    )
    assert summary.status_code == 200
    assert summary.json["data"]["total_cash_collected_inr"] == "7500.00"
    assert summary.json["data"]["claim_outcomes"][1]["status"] == (
        "PARTIALLY_APPROVED"
    )
    assert agent_summary.json["data"]["total_customers"] == 0
    assert agent_summary.json["data"]["total_claimed_inr"] == "10000.00"
    assert external_claim.status_code == 200
    assert set(external_claim.json["data"]["customer"]) == {
        "id",
        "name",
        "email",
        "phone",
    }
    assert audit.status_code == 200
    assert audit.json["meta"]["total"] == 2
