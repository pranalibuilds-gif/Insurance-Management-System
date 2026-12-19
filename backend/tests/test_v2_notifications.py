from datetime import UTC, datetime
from uuid import UUID

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.extensions import db
from app.models import Customer, Document, Notification, Policy, User
from app.models.enums import (
    ClaimReviewStatus,
    DocumentType,
    KycStatus,
    PolicyType,
    UserRole,
    VerificationStatus,
)
from app.services.notification_service import NotificationService
from app.services.policy_service import PolicyService
from app.utils.security import hash_password

_PASSWORD = "v2-notification-password"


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
    admin = _create_user("Notice Admin", "notice-admin@example.test", UserRole.ADMIN)
    second_admin = _create_user(
        "Notice Admin Two", "notice-admin-two@example.test", UserRole.ADMIN
    )
    agent = _create_user("Notice Agent", "notice-agent@example.test", UserRole.AGENT)
    second_agent = _create_user(
        "Notice Agent Two", "notice-agent-two@example.test", UserRole.AGENT
    )
    customer_user = _create_user(
        "Notice Customer",
        "notice-customer@example.test",
        UserRole.CUSTOMER,
    )
    unassigned_user = _create_user(
        "Unassigned Customer",
        "notice-unassigned@example.test",
        UserRole.CUSTOMER,
    )
    customer = Customer(
        user_id=customer_user.id,
        assigned_agent_id=agent.id,
        name=customer_user.name,
        email=customer_user.email,
        kyc_status=KycStatus.VERIFIED,
    )
    unassigned_customer = Customer(
        user_id=unassigned_user.id,
        assigned_agent_id=None,
        name=unassigned_user.name,
        email=unassigned_user.email,
        kyc_status=KycStatus.VERIFIED,
    )
    db.session.add_all([customer, unassigned_customer])
    db.session.commit()

    admin_headers = _headers(client, admin.email)
    second_admin_headers = _headers(client, second_admin.email)
    agent_headers = _headers(client, agent.email)
    second_agent_headers = _headers(client, second_agent.email)
    customer_headers = _headers(client, customer_user.email)
    unassigned_customer_headers = _headers(client, unassigned_user.email)
    product = client.post(
        "/api/v1/products",
        headers=admin_headers,
        json={
            "code": "V2-NOTIFY",
            "name": "Notification Plan",
            "policy_type": PolicyType.HEALTH.value,
            "description": "Notification tests",
            "coverage_amount": "100000.00",
            "base_premium": "1200.00",
            "duration_days": 365,
        },
    )
    assert product.status_code == 201, product.json
    return {
        "admin": admin,
        "second_admin": second_admin,
        "agent": agent,
        "second_agent": second_agent,
        "customer": customer,
        "unassigned_customer": unassigned_customer,
        "admin_headers": admin_headers,
        "second_admin_headers": second_admin_headers,
        "agent_headers": agent_headers,
        "second_agent_headers": second_agent_headers,
        "customer_headers": customer_headers,
        "unassigned_customer_headers": unassigned_customer_headers,
        "product": product.json["data"],
    }


def _issue_policy(client, world, customer=None, issuer_headers=None):
    customer = customer or world["customer"]
    response = client.post(
        "/api/v1/policies",
        headers=issuer_headers or world["agent_headers"],
        json={
            "customer_id": str(customer.id),
            "product_id": world["product"]["id"],
        },
    )
    assert response.status_code == 201, response.json
    return response.json["data"]


def _activate_policy(client, world, policy, customer_headers=None):
    response = client.post(
        f"/api/v1/payments/policies/{policy['id']}/execute",
        headers=customer_headers or world["customer_headers"],
        json={"outcome": "SUCCESS"},
    )
    assert response.status_code == 201, response.json
    return response.json["data"]


def _notifications(user_id, event_type=None, entity_id=None):
    statement = select(Notification).where(Notification.user_id == user_id)
    if event_type is not None:
        statement = statement.where(Notification.event_type == event_type)
    if entity_id is not None:
        statement = statement.where(Notification.entity_id == entity_id)
    return db.session.execute(statement).scalars().all()


def test_policy_payment_endorsement_and_unlinked_customer_notifications(client):
    world = _world(client)
    policy = _issue_policy(client, world)
    customer_id = world["customer"].user_id

    assert [row.event_type for row in _notifications(customer_id)] == [
        "POLICY_ISSUED"
    ]

    failed = client.post(
        f"/api/v1/payments/policies/{policy['id']}/execute",
        headers=world["customer_headers"],
        json={"outcome": "FAILED"},
    )
    assert failed.status_code == 201
    _activate_policy(client, world, policy)
    events = [row.event_type for row in _notifications(customer_id)]
    assert events.count("PAYMENT_FAILED") == 1
    assert events.count("PAYMENT_PAID") == 1
    assert events.count("POLICY_ACTIVATED") == 1

    endorsement = client.post(
        f"/api/v1/policies/{policy['id']}/endorsements",
        headers=world["admin_headers"],
        json={
            "new_coverage_amount": "120000.00",
            "reason": "Additional protection",
        },
    )
    assert endorsement.status_code == 201, endorsement.json
    endorsement_id = UUID(endorsement.json["data"]["id"])
    assert len(
        _notifications(customer_id, "POLICY_ENDORSED", endorsement_id)
    ) == 1
    assert len(
        _notifications(world["agent"].id, "POLICY_ENDORSED", endorsement_id)
    ) == 1

    cancelled_policy = _issue_policy(client, world)
    _activate_policy(client, world, cancelled_policy)
    cancellation = client.post(
        f"/api/v1/policies/{cancelled_policy['id']}/cancel",
        headers=world["admin_headers"],
        json={"cancellation_reason": "Customer request"},
    )
    assert cancellation.status_code == 200, cancellation.json
    cancelled_id = UUID(cancelled_policy["id"])
    assert len(
        _notifications(customer_id, "POLICY_CANCELLED", cancelled_id)
    ) == 1
    assert len(
        _notifications(world["agent"].id, "POLICY_CANCELLED", cancelled_id)
    ) == 1

    unlinked = Customer(
        user_id=None,
        assigned_agent_id=world["agent"].id,
        name="Unlinked Customer",
        email="unlinked-customer@example.test",
        kyc_status=KycStatus.VERIFIED,
    )
    db.session.add(unlinked)
    db.session.commit()
    unlinked_policy = _issue_policy(
        client,
        world,
        customer=unlinked,
        issuer_headers=world["admin_headers"],
    )
    assert not _notifications(
        world["agent"].id,
        "POLICY_ISSUED",
        UUID(unlinked_policy["id"]),
    )
    assert db.session.scalar(
        select(func.count(Notification.id)).where(
            Notification.entity_id == UUID(unlinked_policy["id"]),
            Notification.event_type == "POLICY_ISSUED",
        )
    ) == 0


def test_claim_notification_assignment_reassignment_and_adjudication(client):
    world = _world(client)
    assigned_policy = _issue_policy(client, world)
    _activate_policy(client, world, assigned_policy)
    unassigned_policy = _issue_policy(
        client,
        world,
        customer=world["unassigned_customer"],
        issuer_headers=world["admin_headers"],
    )
    _activate_policy(
        client,
        world,
        unassigned_policy,
        world["unassigned_customer_headers"],
    )

    assigned_claim = client.post(
        "/api/v1/claims",
        headers=world["customer_headers"],
        json={
            "policy_id": assigned_policy["id"],
            "incident_at": datetime.now(UTC).isoformat(),
            "claimed_amount": "500.00",
            "reason": "Covered incident",
        },
    )
    assert assigned_claim.status_code == 201, assigned_claim.json
    assigned_claim_id = UUID(assigned_claim.json["data"]["id"])
    assert len(
        _notifications(
            world["agent"].id, "CLAIM_SUBMITTED", assigned_claim_id
        )
    ) == 1

    unassigned_claim = client.post(
        "/api/v1/claims",
        headers=world["unassigned_customer_headers"],
        json={
            "policy_id": unassigned_policy["id"],
            "incident_at": datetime.now(UTC).isoformat(),
            "claimed_amount": "700.00",
            "reason": "Unassigned covered incident",
        },
    )
    assert unassigned_claim.status_code == 201, unassigned_claim.json
    unassigned_claim_id = UUID(unassigned_claim.json["data"]["id"])
    for admin in (world["admin"], world["second_admin"]):
        assert len(
            _notifications(admin.id, "CLAIM_SUBMITTED", unassigned_claim_id)
        ) == 1

    reassigned = client.post(
        f"/api/v1/claims/{assigned_claim_id}/reassign",
        headers=world["admin_headers"],
        json={"assigned_agent_id": str(world["second_agent"].id)},
    )
    assert reassigned.status_code == 200, reassigned.json
    repeated = client.post(
        f"/api/v1/claims/{assigned_claim_id}/reassign",
        headers=world["admin_headers"],
        json={"assigned_agent_id": str(world["second_agent"].id)},
    )
    assert repeated.status_code == 200, repeated.json
    assert len(
        _notifications(
            world["second_agent"].id, "CLAIM_REASSIGNED", assigned_claim_id
        )
    ) == 1

    under_review = client.patch(
        f"/api/v1/claims/{assigned_claim_id}/adjudicate",
        headers=world["admin_headers"],
        json={"review_status": ClaimReviewStatus.UNDER_REVIEW.value},
    )
    assert under_review.status_code == 200, under_review.json
    assert not _notifications(
        world["customer"].user_id, "CLAIM_ADJUDICATED", assigned_claim_id
    )
    decided = client.patch(
        f"/api/v1/claims/{assigned_claim_id}/adjudicate",
        headers=world["admin_headers"],
        json={
            "review_status": ClaimReviewStatus.APPROVED.value,
            "approved_amount": "500.00",
            "reviewer_remarks": "Approved",
        },
    )
    assert decided.status_code == 200, decided.json
    assert len(
        _notifications(
            world["customer"].user_id, "CLAIM_ADJUDICATED", assigned_claim_id
        )
    ) == 1


def test_document_verification_notifies_only_on_status_transitions(client):
    world = _world(client)
    document = Document(
        customer_id=world["customer"].id,
        uploaded_by_user_id=world["customer"].user_id,
        document_type=DocumentType.KYC_ID,
        file_name="identity.pdf",
        stored_path="notification-test/identity.pdf",
        mime_type="application/pdf",
        file_size_bytes=100,
        verification_status=VerificationStatus.PENDING,
    )
    db.session.add(document)
    db.session.commit()
    document_id = document.id

    verified = client.patch(
        f"/api/v1/documents/{document_id}/verify",
        headers=world["admin_headers"],
        json={"verification_status": VerificationStatus.VERIFIED.value},
    )
    assert verified.status_code == 200, verified.json
    assert len(
        _notifications(
            world["customer"].user_id, "DOCUMENT_VERIFIED", document_id
        )
    ) == 1
    repeated = client.patch(
        f"/api/v1/documents/{document_id}/verify",
        headers=world["admin_headers"],
        json={"verification_status": VerificationStatus.VERIFIED.value},
    )
    assert repeated.status_code == 200, repeated.json
    assert len(
        _notifications(
            world["customer"].user_id, "DOCUMENT_VERIFIED", document_id
        )
    ) == 1

    rejected = client.patch(
        f"/api/v1/documents/{document_id}/verify",
        headers=world["admin_headers"],
        json={"verification_status": VerificationStatus.REJECTED.value},
    )
    assert rejected.status_code == 200, rejected.json
    assert len(
        _notifications(
            world["customer"].user_id, "DOCUMENT_REJECTED", document_id
        )
    ) == 1
    repeated_rejection = client.patch(
        f"/api/v1/documents/{document_id}/verify",
        headers=world["admin_headers"],
        json={"verification_status": VerificationStatus.REJECTED.value},
    )
    assert repeated_rejection.status_code == 200, repeated_rejection.json
    assert len(
        _notifications(
            world["customer"].user_id, "DOCUMENT_REJECTED", document_id
        )
    ) == 1


def test_notification_list_filters_counts_ownership_and_read_operations(client):
    world = _world(client)
    customer_id = world["customer"].user_id
    NotificationService.notify(
        customer_id, "A", "One", "First", "Policy", UUID(int=1)
    )
    NotificationService.notify(
        customer_id, "B", "Two", "Second", "Policy", UUID(int=2)
    )
    NotificationService.notify(
        customer_id, "C", "Three", "Third", None, None
    )
    NotificationService.notify(
        world["unassigned_customer"].user_id,
        "OTHER",
        "Other",
        "Private",
    )
    db.session.flush()
    first = db.session.execute(
        select(Notification)
        .where(Notification.user_id == customer_id)
        .order_by(Notification.created_at, Notification.id)
    ).scalars().first()
    first.is_read = True
    first.read_at = datetime.now(UTC)
    db.session.commit()

    listing = client.get(
        "/api/v1/notifications?page=1&per_page=2",
        headers=world["customer_headers"],
    )
    assert listing.status_code == 200
    assert len(listing.json["data"]) == 2
    assert listing.json["meta"]["total"] == 3
    assert listing.json["meta"]["unread_count"] == 2

    filtered = client.get(
        "/api/v1/notifications?is_read=true",
        headers=world["customer_headers"],
    )
    assert filtered.status_code == 200
    assert filtered.json["meta"]["total"] == 1
    assert filtered.json["meta"]["unread_count"] == 2
    notification_id = filtered.json["data"][0]["id"]

    unread = client.get(
        "/api/v1/notifications?is_read=false",
        headers=world["customer_headers"],
    )
    assert unread.status_code == 200
    unread_id = unread.json["data"][0]["id"]
    marked = client.patch(
        f"/api/v1/notifications/{unread_id}/read",
        headers=world["customer_headers"],
    )
    assert marked.status_code == 200
    assert marked.json["data"]["is_read"] is True
    read_at = marked.json["data"]["read_at"]
    repeated = client.patch(
        f"/api/v1/notifications/{unread_id}/read",
        headers=world["customer_headers"],
    )
    assert repeated.json["data"]["read_at"] == read_at

    foreign = client.patch(
        f"/api/v1/notifications/{notification_id}/read",
        headers=world["unassigned_customer_headers"],
    )
    assert foreign.status_code == 404
    read_all = client.post(
        "/api/v1/notifications/read-all",
        headers=world["customer_headers"],
    )
    assert read_all.status_code == 200
    assert read_all.json["data"]["updated_count"] == 1
    refreshed = client.get(
        "/api/v1/notifications",
        headers=world["customer_headers"],
    )
    assert refreshed.json["meta"]["unread_count"] == 0
    assert db.session.scalar(
        select(func.count(Notification.id)).where(
            Notification.user_id == world["unassigned_customer"].user_id
        )
    ) == 1


def test_failed_domain_commit_rolls_back_notifications_and_policy(client, monkeypatch):
    world = _world(client)
    before_notifications = db.session.scalar(
        select(func.count(Notification.id))
    )
    before_policies = db.session.scalar(select(func.count(Policy.id)))

    def fail_commit(_session):
        raise RuntimeError("simulated commit failure")

    monkeypatch.setattr(Session, "commit", fail_commit)
    with pytest.raises(RuntimeError, match="simulated commit failure"):
        PolicyService.issue_policy(
            {
                "customer_id": world["customer"].id,
                "product_id": UUID(world["product"]["id"]),
            },
            world["agent"],
        )
    db.session.rollback()

    assert db.session.scalar(select(func.count(Notification.id))) == (
        before_notifications
    )
    assert db.session.scalar(select(func.count(Policy.id))) == before_policies
