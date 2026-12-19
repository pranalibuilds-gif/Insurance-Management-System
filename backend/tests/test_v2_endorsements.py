from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from app.extensions import db
from app.models import AuditLog, Claim, Customer, Policy, PremiumPayment, User
from app.models.enums import (
    ClaimAssignmentStatus,
    ClaimReviewStatus,
    KycStatus,
    UserRole,
)
from app.utils.security import hash_password


_PASSWORD = "v2-endorsement-password"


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


def _headers(client, email):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": _PASSWORD},
    )
    assert response.status_code == 200, response.json
    return {"Authorization": f"Bearer {response.json['data']['access_token']}"}


def _world(client):
    admin = _create_user(
        "Endorsement Admin", "endorse-admin@example.test", UserRole.ADMIN
    )
    agent = _create_user(
        "Endorsement Agent", "endorse-agent@example.test", UserRole.AGENT
    )
    other_agent = _create_user(
        "Other Agent", "endorse-other-agent@example.test", UserRole.AGENT
    )
    customer_user = _create_user(
        "Endorsement Customer",
        "endorse-customer@example.test",
        UserRole.CUSTOMER,
    )
    other_customer_user = _create_user(
        "Other Customer",
        "endorse-other-customer@example.test",
        UserRole.CUSTOMER,
    )
    customer_record = Customer(
        user_id=customer_user.id,
        assigned_agent_id=agent.id,
        name=customer_user.name,
        email=customer_user.email,
        kyc_status=KycStatus.VERIFIED,
    )
    other_customer_record = Customer(
        user_id=other_customer_user.id,
        assigned_agent_id=other_agent.id,
        name=other_customer_user.name,
        email=other_customer_user.email,
        kyc_status=KycStatus.VERIFIED,
    )
    db.session.add_all([customer_record, other_customer_record])
    db.session.commit()

    admin_headers = _headers(client, admin.email)
    agent_headers = _headers(client, agent.email)
    other_agent_headers = _headers(client, other_agent.email)
    customer_headers = _headers(client, customer_user.email)
    other_customer_headers = _headers(client, other_customer_user.email)
    product = client.post(
        "/api/v1/products",
        headers=admin_headers,
        json={
            "code": "V2-ENDORSE",
            "name": "Endorsement Plan",
            "policy_type": "HEALTH",
            "description": "Phase 2 endorsement test",
            "coverage_amount": "100000.00",
            "base_premium": "1200.00",
            "duration_days": 365,
        },
    )
    assert product.status_code == 201, product.json
    return {
        "admin_headers": admin_headers,
        "agent_headers": agent_headers,
        "other_agent_headers": other_agent_headers,
        "customer_headers": customer_headers,
        "other_customer_headers": other_customer_headers,
        "customer": customer_record,
        "product": product.json["data"],
    }


def _issue_policy(client, world, activate=False):
    response = client.post(
        "/api/v1/policies",
        headers=world["agent_headers"],
        json={
            "customer_id": str(world["customer"].id),
            "product_id": world["product"]["id"],
        },
    )
    assert response.status_code == 201, response.json
    policy = response.json["data"]
    if activate:
        payment = client.post(
            f"/api/v1/payments/policies/{policy['id']}/execute",
            headers=world["customer_headers"],
            json={"outcome": "SUCCESS"},
        )
        assert payment.status_code == 201, payment.json
    return policy


def _post_endorsement(client, world, policy_id, data, headers=None):
    return client.post(
        f"/api/v1/policies/{policy_id}/endorsements",
        headers=headers or world["admin_headers"],
        json=data,
    )


def test_endorsement_is_admin_only_and_gates_policy_state(client):
    world = _world(client)
    pending = _issue_policy(client, world)

    assert _post_endorsement(
        client,
        world,
        pending["id"],
        {"new_coverage_amount": "90000.00", "reason": "Admin change"},
        world["agent_headers"],
    ).status_code == 403
    assert _post_endorsement(
        client,
        world,
        pending["id"],
        {"new_coverage_amount": "90000.00", "reason": "Customer change"},
        world["customer_headers"],
    ).status_code == 403
    assert _post_endorsement(
        client,
        world,
        pending["id"],
        {"new_coverage_amount": "90000.00", "reason": "Pending policy"},
    ).status_code == 409

    expired = _issue_policy(client, world, activate=True)
    expired_policy = db.session.get(Policy, UUID(expired["id"]))
    expired_policy.end_date = datetime.now(timezone.utc) - timedelta(days=1)
    expired_policy.start_date = expired_policy.end_date - timedelta(
        days=expired_policy.duration_days
    )
    db.session.commit()
    assert _post_endorsement(
        client,
        world,
        expired["id"],
        {"new_coverage_amount": "90000.00", "reason": "Expired policy"},
    ).status_code == 409

    cancelled = _issue_policy(client, world)
    cancelled_response = client.post(
        f"/api/v1/policies/{cancelled['id']}/cancel",
        headers=world["admin_headers"],
        json={"cancellation_reason": "Customer request"},
    )
    assert cancelled_response.status_code == 200
    assert _post_endorsement(
        client,
        world,
        cancelled["id"],
        {"new_coverage_amount": "90000.00", "reason": "Cancelled policy"},
    ).status_code == 409


def test_coverage_reduction_respects_approved_exposure_without_billing(client):
    world = _world(client)
    policy_data = _issue_policy(client, world, activate=True)
    policy = db.session.get(Policy, UUID(policy_data["id"]))
    now = datetime.now(timezone.utc)
    claim = Claim(
        policy_id=policy.id,
        incident_at=now - timedelta(days=1),
        claimed_amount=Decimal("70000.00"),
        approved_amount=Decimal("70000.00"),
        reason="Approved medical costs",
        assignment_status=ClaimAssignmentStatus.UNASSIGNED,
        review_status=ClaimReviewStatus.APPROVED,
        reviewer_remarks="Approved",
        resolved_at=now,
    )
    db.session.add(claim)
    db.session.commit()
    payment_count = db.session.scalar(
        db.select(db.func.count(PremiumPayment.id)).where(
            PremiumPayment.policy_id == policy.id
        )
    )

    rejected = _post_endorsement(
        client,
        world,
        policy_data["id"],
        {"new_coverage_amount": "69999.99", "reason": "Reduce limit"},
    )
    assert rejected.status_code == 409, rejected.json

    accepted = _post_endorsement(
        client,
        world,
        policy_data["id"],
        {"new_coverage_amount": "70000.00", "reason": "Align limit"},
    )
    assert accepted.status_code == 201, accepted.json
    assert accepted.json["data"]["endorsement_type"] == "COVERAGE_CHANGE"
    assert accepted.json["data"]["previous_terms"]["coverage_amount"] == "100000.00"
    assert accepted.json["data"]["new_terms"]["coverage_amount"] == "70000.00"
    assert db.session.scalar(
        db.select(db.func.count(PremiumPayment.id)).where(
            PremiumPayment.policy_id == policy.id
        )
    ) == payment_count


def test_duration_and_combined_endorsements_are_audited_atomically(client):
    world = _world(client)
    policy_data = _issue_policy(client, world, activate=True)

    combined = _post_endorsement(
        client,
        world,
        policy_data["id"],
        {
            "new_coverage_amount": "120000.00",
            "new_duration_days": 730,
            "reason": "Approved benefit extension",
        },
    )
    assert combined.status_code == 201, combined.json
    row = combined.json["data"]
    assert row["endorsement_type"] == "COMBINED"
    assert row["previous_terms"]["duration_days"] == 365
    assert row["new_terms"]["duration_days"] == 730
    assert row["new_terms"]["coverage_amount"] == "120000.00"

    policy = db.session.get(Policy, UUID(policy_data["id"]))
    assert policy.coverage_amount == Decimal("120000.00")
    assert policy.duration_days == 730
    assert policy.end_date == policy.start_date + timedelta(days=730)

    audit = db.session.execute(
        db.select(AuditLog).where(
            AuditLog.action == "POLICY_ENDORSED",
            AuditLog.entity_id == UUID(row["id"]),
        )
    ).scalar_one()
    assert audit.changes["new_terms"] == row["new_terms"]

    extended_end = datetime.fromisoformat(row["new_terms"]["end_date"])
    duration_only = _post_endorsement(
        client,
        world,
        policy_data["id"],
        {
            "new_end_date": (extended_end + timedelta(days=60)).isoformat(),
            "reason": "Additional approved period",
        },
    )
    assert duration_only.status_code == 201, duration_only.json
    assert duration_only.json["data"]["endorsement_type"] == "DURATION_EXTENSION"
    assert duration_only.json["data"]["new_terms"]["duration_days"] == 790


def test_endorsement_rejects_noop_and_invalid_extension(client):
    world = _world(client)
    policy_data = _issue_policy(client, world, activate=True)

    assert _post_endorsement(
        client,
        world,
        policy_data["id"],
        {"new_coverage_amount": "100000.00", "reason": "No change"},
    ).status_code == 422
    assert _post_endorsement(
        client,
        world,
        policy_data["id"],
        {"new_duration_days": 365, "reason": "No extension"},
    ).status_code == 422
    assert _post_endorsement(
        client,
        world,
        policy_data["id"],
        {"reason": "No terms"},
    ).status_code == 422


def test_endorsement_listing_uses_policy_portfolio_scope(client):
    world = _world(client)
    policy_data = _issue_policy(client, world, activate=True)
    endorsement = _post_endorsement(
        client,
        world,
        policy_data["id"],
        {"new_coverage_amount": "110000.00", "reason": "Increase limit"},
    )
    assert endorsement.status_code == 201

    url = f"/api/v1/policies/{policy_data['id']}/endorsements"
    for headers in (
        world["admin_headers"],
        world["agent_headers"],
        world["customer_headers"],
    ):
        response = client.get(url, headers=headers)
        assert response.status_code == 200, response.json
        assert response.json["meta"]["total"] == 1
        assert response.json["data"][0]["id"] == endorsement.json["data"]["id"]

    assert client.get(
        url, headers=world["other_agent_headers"]
    ).status_code == 404
    assert client.get(
        url, headers=world["other_customer_headers"]
    ).status_code == 404
