from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
from uuid import UUID

import pytest

from app.extensions import db
from app.models import (
    AuditLog,
    Claim,
    Customer,
    Document,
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
from app.services.storage_service import LocalDiskStorageProvider
from app.utils.errors import NotFoundError
from app.utils.security import hash_password

_PASSWORD = "phase5-password"


def _create_world(unassigned=False, coverage=Decimal("500000.00")):
    password_hash = hash_password(_PASSWORD)

    def create_user(name, email, role):
        user = User(
            name=name,
            email=email,
            password_hash=password_hash,
            role=role,
        )
        db.session.add(user)
        db.session.flush()
        return user

    admin = create_user("Admin", "admin@phase5.test", UserRole.ADMIN)
    agent_a = create_user("Agent A", "agent-a@phase5.test", UserRole.AGENT)
    agent_b = create_user("Agent B", "agent-b@phase5.test", UserRole.AGENT)
    customer_user = create_user(
        "Customer One", "customer-one@phase5.test", UserRole.CUSTOMER
    )
    other_customer_user = create_user(
        "Customer Two", "customer-two@phase5.test", UserRole.CUSTOMER
    )
    customer = Customer(
        user_id=customer_user.id,
        assigned_agent_id=None if unassigned else agent_a.id,
        name=customer_user.name,
        email=customer_user.email,
        phone="555-0123",
        address="12 Main Street",
        kyc_status=KycStatus.VERIFIED,
    )
    other_customer = Customer(
        user_id=other_customer_user.id,
        assigned_agent_id=agent_a.id,
        name=other_customer_user.name,
        email=other_customer_user.email,
        kyc_status=KycStatus.VERIFIED,
    )
    product = PolicyProduct(
        code="PHASE5-HEALTH",
        name="Phase 5 Health",
        policy_type=PolicyType.HEALTH,
        coverage_amount=coverage,
        base_premium=Decimal("1000.00"),
        duration_days=365,
        is_active=True,
    )
    db.session.add_all([customer, other_customer, product])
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
    now = datetime.now(timezone.utc)
    policy = Policy(
        customer_id=customer.id,
        product_id=product.id,
        product_version_id=product_version.id,
        policy_type=PolicyType.HEALTH,
        coverage_amount=coverage,
        premium_amount=Decimal("1000.00"),
        duration_days=365,
        status=PolicyStatus.ACTIVE,
        start_date=now - timedelta(days=30),
        end_date=now + timedelta(days=335),
    )
    other_policy = Policy(
        customer_id=other_customer.id,
        product_id=product.id,
        product_version_id=product_version.id,
        policy_type=PolicyType.HEALTH,
        coverage_amount=coverage,
        premium_amount=Decimal("1000.00"),
        duration_days=365,
        status=PolicyStatus.ACTIVE,
        start_date=now - timedelta(days=30),
        end_date=now + timedelta(days=335),
    )
    db.session.add_all([policy, other_policy])
    db.session.commit()
    return {
        "admin": admin,
        "agent_a": agent_a,
        "agent_b": agent_b,
        "customer_user": customer_user,
        "other_customer_user": other_customer_user,
        "customer": customer,
        "other_customer": other_customer,
        "product": product,
        "product_version": product_version,
        "policy": policy,
        "other_policy": other_policy,
    }


def _headers(client, email):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": _PASSWORD},
    )
    assert response.status_code == 200, response.json
    return {
        "Authorization": f"Bearer {response.json['data']['access_token']}"
    }


def _submit_claim(client, headers, policy_id, incident_at, amount="100.00"):
    if incident_at.tzinfo is None:
        incident_at = incident_at.replace(tzinfo=timezone.utc)
    return client.post(
        "/api/v1/claims",
        headers=headers,
        json={
            "policy_id": str(policy_id),
            "incident_at": incident_at.isoformat(),
            "claimed_amount": amount,
            "reason": "Medical expense",
        },
    )


def _create_claim(policy, amount=Decimal("100.00"), assigned_agent_id=None):
    assignment_status = (
        ClaimAssignmentStatus.ASSIGNED
        if assigned_agent_id is not None
        else ClaimAssignmentStatus.UNASSIGNED
    )
    claim = Claim(
        policy_id=policy.id,
        incident_at=datetime.now(timezone.utc) - timedelta(days=2),
        claimed_amount=amount,
        reason="Test incident",
        assignment_status=assignment_status,
        assigned_agent_id=assigned_agent_id,
        review_status=ClaimReviewStatus.SUBMITTED,
    )
    db.session.add(claim)
    db.session.commit()
    return claim


def _upload_document(
    client,
    headers,
    customer_id,
    *,
    document_type="KYC_ID",
    claim_id=None,
    content=b"%PDF-1.7\nsample",
    filename="identity.pdf",
    mime_type="application/pdf",
):
    form_data = {
        "customer_id": str(customer_id),
        "document_type": document_type,
        "file": (BytesIO(content), filename, mime_type),
    }
    if claim_id is not None:
        form_data["claim_id"] = str(claim_id)
    return client.post(
        "/api/v1/documents",
        headers=headers,
        data=form_data,
        content_type="multipart/form-data",
    )


@pytest.mark.parametrize(
    ("filename", "mime_type", "content"),
    [
        ("identity.pdf", "application/pdf", b"%PDF-1.7\nbody"),
        ("identity.jpeg", "image/jpeg", b"\xff\xd8\xffjpeg-data"),
        ("identity.png", "image/png", b"\x89PNG\r\n\x1a\npng-data"),
    ],
)
def test_document_upload_validates_signatures_and_uses_uuid_storage(
    client, app, tmp_path, filename, mime_type, content
):
    app.config["UPLOAD_DIR"] = tmp_path
    world = _create_world()
    customer_headers = _headers(client, world["customer_user"].email)

    uploaded = _upload_document(
        client,
        customer_headers,
        world["customer"].id,
        content=content,
        filename=filename,
        mime_type=mime_type,
    )

    assert uploaded.status_code == 201, uploaded.json
    assert "stored_path" not in uploaded.json["data"]
    with app.app_context():
        document = db.session.get(Document, UUID(uploaded.json["data"]["id"]))
        stored_path = tmp_path / document.stored_path
        assert stored_path.parent == tmp_path
        assert UUID(stored_path.stem)
        assert stored_path.read_bytes() == content
        assert document.file_size_bytes == len(content)
        provider = LocalDiskStorageProvider(tmp_path)
        with pytest.raises(NotFoundError):
            provider.open("..\\outside.pdf")


def test_document_upload_rejects_spoofed_mime_extension_and_oversized_files(
    client, app, tmp_path
):
    app.config["UPLOAD_DIR"] = tmp_path
    world = _create_world()
    headers = _headers(client, world["customer_user"].email)

    spoofed = _upload_document(
        client,
        headers,
        world["customer"].id,
        content=b"MZ\x00not-a-pdf",
    )
    mismatched = _upload_document(
        client,
        headers,
        world["customer"].id,
        filename="identity.png",
        mime_type="application/pdf",
    )
    oversized = _upload_document(
        client,
        headers,
        world["customer"].id,
        content=b"%PDF-" + b"x" * (10 * 1024 * 1024),
    )

    assert spoofed.status_code == 422
    assert mismatched.status_code == 422
    assert oversized.status_code == 422
    assert list(tmp_path.iterdir()) == []


def test_document_downloads_are_scoped_and_verification_is_audited(
    client, app, tmp_path
):
    app.config["UPLOAD_DIR"] = tmp_path
    world = _create_world()
    customer_headers = _headers(client, world["customer_user"].email)
    agent_headers = _headers(client, world["agent_a"].email)
    other_agent_headers = _headers(client, world["agent_b"].email)

    uploaded = _upload_document(
        client, customer_headers, world["customer"].id
    )
    document_id = uploaded.json["data"]["id"]
    assert uploaded.status_code == 201

    download = client.get(
        f"/api/v1/documents/{document_id}/download",
        headers=agent_headers,
    )
    denied = client.get(
        f"/api/v1/documents/{document_id}/download",
        headers=other_agent_headers,
    )
    verified = client.patch(
        f"/api/v1/documents/{document_id}/verify",
        headers=agent_headers,
        json={
            "verification_status": "VERIFIED",
            "notes": "Identity checked",
        },
    )

    assert download.status_code == 200
    assert download.data.startswith(b"%PDF-")
    assert download.headers["X-Content-Type-Options"] == "nosniff"
    assert denied.status_code == 404
    assert verified.status_code == 200
    assert verified.json["data"]["verification_status"] == "VERIFIED"
    with app.app_context():
        audit = db.session.execute(
            db.select(AuditLog).where(
                AuditLog.action == "DOCUMENT_VERIFIED",
                AuditLog.entity_id == UUID(document_id),
            )
        ).scalar_one()
        assert audit.changes["notes"] == "Identity checked"


def test_claim_submission_enforces_ownership_and_half_open_coverage_window(client):
    world = _create_world()
    customer_headers = _headers(client, world["customer_user"].email)
    policy = world["policy"]
    start_date = policy.start_date
    end_date = policy.end_date

    at_start = _submit_claim(
        client, customer_headers, policy.id, start_date
    )
    at_end = _submit_claim(client, customer_headers, policy.id, end_date)
    other_policy = _submit_claim(
        client,
        customer_headers,
        world["other_policy"].id,
        datetime.now(timezone.utc),
    )

    assert at_start.status_code == 201, at_start.json
    assert at_start.json["data"]["assignment_status"] == "ASSIGNED"
    assert at_end.status_code == 422
    assert other_policy.status_code == 404


def test_claim_submission_rejects_pending_policy_and_honors_cancellation_cutoff(
    client, app
):
    world = _create_world()
    customer_headers = _headers(client, world["customer_user"].email)
    pending = Policy(
        customer_id=world["customer"].id,
        product_id=world["product"].id,
        product_version_id=world["product_version"].id,
        policy_type=PolicyType.HEALTH,
        coverage_amount=Decimal("500000.00"),
        premium_amount=Decimal("1000.00"),
        duration_days=365,
        status=PolicyStatus.PENDING_PAYMENT,
    )
    db.session.add(pending)
    db.session.commit()
    pending_claim = _submit_claim(
        client, customer_headers, pending.id, datetime.now(timezone.utc)
    )

    cancelled_at = datetime.now(timezone.utc) - timedelta(days=2)
    cancelled_policy = Policy(
        customer_id=world["customer"].id,
        product_id=world["product"].id,
        product_version_id=world["product_version"].id,
        policy_type=PolicyType.HEALTH,
        coverage_amount=Decimal("500000.00"),
        premium_amount=Decimal("1000.00"),
        duration_days=365,
        status=PolicyStatus.CANCELLED,
        start_date=cancelled_at - timedelta(days=10),
        end_date=cancelled_at + timedelta(days=10),
        cancelled_at=cancelled_at,
    )
    db.session.add(cancelled_policy)
    db.session.commit()
    at_cutoff = _submit_claim(
        client,
        customer_headers,
        cancelled_policy.id,
        cancelled_at,
    )
    before_cutoff = _submit_claim(
        client,
        customer_headers,
        cancelled_policy.id,
        cancelled_at - timedelta(microseconds=1),
    )

    assert pending_claim.status_code == 422
    assert at_cutoff.status_code == 422
    assert before_cutoff.status_code == 201, before_cutoff.json


def test_unassigned_customers_claims_enter_admin_queue(client):
    world = _create_world(unassigned=True)
    customer_headers = _headers(client, world["customer_user"].email)
    admin_headers = _headers(client, world["admin"].email)
    claim = _submit_claim(
        client,
        customer_headers,
        world["policy"].id,
        datetime.now(timezone.utc),
    )

    assert claim.status_code == 201, claim.json
    assert claim.json["data"]["assignment_status"] == "UNASSIGNED"
    assert claim.json["data"]["assigned_agent_id"] is None
    queue = client.get(
        "/api/v1/claims?assignment_status=UNASSIGNED",
        headers=admin_headers,
    )
    assert queue.status_code == 200
    assert queue.json["meta"]["total"] == 1


def test_reassigned_agent_gets_only_claim_scope_and_linked_evidence(
    client, app, tmp_path
):
    app.config["UPLOAD_DIR"] = tmp_path
    world = _create_world()
    customer_headers = _headers(client, world["customer_user"].email)
    admin_headers = _headers(client, world["admin"].email)
    agent_b_headers = _headers(client, world["agent_b"].email)
    kyc = _upload_document(
        client, customer_headers, world["customer"].id
    )
    claim = _create_claim(world["policy"], assigned_agent_id=world["agent_a"].id)
    evidence = _upload_document(
        client,
        customer_headers,
        world["customer"].id,
        document_type="CLAIM_EVIDENCE",
        claim_id=claim.id,
        filename="evidence.png",
        mime_type="image/png",
        content=b"\x89PNG\r\n\x1a\nevidence",
    )
    reassigned = client.post(
        f"/api/v1/claims/{claim.id}/reassign",
        headers=admin_headers,
        json={"assigned_agent_id": str(world["agent_b"].id)},
    )
    detail = client.get(
        f"/api/v1/claims/{claim.id}", headers=agent_b_headers
    )
    admin_detail = client.get(
        f"/api/v1/claims/{claim.id}", headers=admin_headers
    )
    customer_profile = client.get(
        f"/api/v1/customers/{world['customer'].id}",
        headers=agent_b_headers,
    )
    evidence_download = client.get(
        f"/api/v1/documents/{evidence.json['data']['id']}/download",
        headers=agent_b_headers,
    )
    kyc_download = client.get(
        f"/api/v1/documents/{kyc.json['data']['id']}/download",
        headers=agent_b_headers,
    )
    doc_list = client.get(
        "/api/v1/documents", headers=agent_b_headers
    )
    unrelated_policy = client.get(
        f"/api/v1/policies/{world['other_policy'].id}",
        headers=agent_b_headers,
    )

    assert reassigned.status_code == 200, reassigned.json
    assert detail.status_code == 200, detail.json
    assert "customer" in detail.json["data"], detail.json
    assert set(detail.json["data"]["customer"]) == {"id", "name", "email", "phone"}
    assert detail.json["data"]["policy"]["remaining_coverage"] == "500000.00"
    assert "address" not in detail.json["data"]
    assert admin_detail.json["data"]["customer"]["address"] == "12 Main Street"
    assert customer_profile.status_code == 404
    assert unrelated_policy.status_code == 404
    assert evidence_download.status_code == 200
    assert kyc_download.status_code == 404
    assert doc_list.json["meta"]["total"] == 1
    assert doc_list.json["data"][0]["document_type"] == "CLAIM_EVIDENCE"

    unsupported_field = client.patch(
        f"/api/v1/claims/{claim.id}/adjudicate",
        headers=agent_b_headers,
        json={
            "review_status": "UNDER_REVIEW",
            "claimed_amount": "0.01",
        },
    )
    under_review = client.patch(
        f"/api/v1/claims/{claim.id}/adjudicate",
        headers=agent_b_headers,
        json={"review_status": "UNDER_REVIEW"},
    )
    decision = client.patch(
        f"/api/v1/claims/{claim.id}/adjudicate",
        headers=agent_b_headers,
        json={
            "review_status": "APPROVED",
            "reviewer_remarks": "Reviewed by reassigned agent",
        },
    )
    assert unsupported_field.status_code == 422
    assert under_review.status_code == 200
    assert decision.status_code == 200, decision.json


def test_adjudication_requires_review_stage_remarks_and_rejects_replay(client, app):
    world = _create_world()
    customer_headers = _headers(client, world["customer_user"].email)
    agent_headers = _headers(client, world["agent_a"].email)
    submitted = _submit_claim(
        client,
        customer_headers,
        world["policy"].id,
        datetime.now(timezone.utc),
        amount="100.00",
    )
    claim_id = submitted.json["data"]["id"]
    premature = client.patch(
        f"/api/v1/claims/{claim_id}/adjudicate",
        headers=agent_headers,
        json={"review_status": "APPROVED", "reviewer_remarks": "Approved"},
    )
    under_review = client.patch(
        f"/api/v1/claims/{claim_id}/adjudicate",
        headers=agent_headers,
        json={"review_status": "UNDER_REVIEW"},
    )
    missing_remarks = client.patch(
        f"/api/v1/claims/{claim_id}/adjudicate",
        headers=agent_headers,
        json={"review_status": "APPROVED"},
    )
    approved = client.patch(
        f"/api/v1/claims/{claim_id}/adjudicate",
        headers=agent_headers,
        json={
            "review_status": "APPROVED",
            "reviewer_remarks": "Approved in full",
        },
    )
    replay = client.patch(
        f"/api/v1/claims/{claim_id}/adjudicate",
        headers=agent_headers,
        json={
            "review_status": "REJECTED",
            "reviewer_remarks": "No longer eligible",
        },
    )

    assert premature.status_code == 409
    assert under_review.status_code == 200
    assert missing_remarks.status_code == 422
    assert approved.status_code == 200, approved.json
    assert approved.json["data"]["approved_amount"] == "100.00"
    assert replay.status_code == 409
    with app.app_context():
        audits = db.session.execute(
            db.select(AuditLog).where(
                AuditLog.action == "CLAIM_ADJUDICATED",
                AuditLog.entity_id == UUID(claim_id),
            )
        ).scalars().all()
        assert {
            audit.changes["review_status"] for audit in audits
        } == {"UNDER_REVIEW", "APPROVED"}


def test_partial_approval_is_capped_by_remaining_coverage_and_rejection_is_zero(
    client,
):
    world = _create_world(coverage=Decimal("100.00"))
    customer_headers = _headers(client, world["customer_user"].email)
    agent_headers = _headers(client, world["agent_a"].email)
    existing = _create_claim(
        world["policy"],
        amount=Decimal("90.00"),
        assigned_agent_id=world["agent_a"].id,
    )
    existing.review_status = ClaimReviewStatus.APPROVED
    existing.approved_amount = Decimal("90.00")
    existing.reviewer_remarks = "Existing decision"
    existing.resolved_at = datetime.now(timezone.utc)
    db.session.commit()

    over_claim = _submit_claim(
        client,
        customer_headers,
        world["policy"].id,
        datetime.now(timezone.utc),
        amount="20.00",
    )
    claim_id = over_claim.json["data"]["id"]
    under_review = client.patch(
        f"/api/v1/claims/{claim_id}/adjudicate",
        headers=agent_headers,
        json={"review_status": "UNDER_REVIEW"},
    )
    full_rejection = client.patch(
        f"/api/v1/claims/{claim_id}/adjudicate",
        headers=agent_headers,
        json={
            "review_status": "APPROVED",
            "reviewer_remarks": "Attempt full approval",
        },
    )
    partial = client.patch(
        f"/api/v1/claims/{claim_id}/adjudicate",
        headers=agent_headers,
        json={
            "review_status": "PARTIALLY_APPROVED",
            "approved_amount": "10.00",
            "reviewer_remarks": "Capped to remaining coverage",
        },
    )
    assert over_claim.status_code == 201
    assert under_review.status_code == 200
    assert full_rejection.status_code == 422
    assert partial.status_code == 200, partial.json
    assert partial.json["data"]["approved_amount"] == "10.00"
    exhausted = _submit_claim(
        client,
        customer_headers,
        world["policy"].id,
        datetime.now(timezone.utc),
        amount="1.00",
    )
    assert exhausted.status_code == 422

    rejection_policy = Policy(
        customer_id=world["customer"].id,
        product_id=world["product"].id,
        product_version_id=world["product_version"].id,
        policy_type=PolicyType.HEALTH,
        coverage_amount=Decimal("100.00"),
        premium_amount=Decimal("1000.00"),
        duration_days=365,
        status=PolicyStatus.ACTIVE,
        start_date=datetime.now(timezone.utc) - timedelta(days=30),
        end_date=datetime.now(timezone.utc) + timedelta(days=335),
    )
    db.session.add(rejection_policy)
    db.session.commit()
    rejected_claim = _submit_claim(
        client,
        customer_headers,
        rejection_policy.id,
        datetime.now(timezone.utc),
        amount="5.00",
    )
    rejected_id = rejected_claim.json["data"]["id"]
    client.patch(
        f"/api/v1/claims/{rejected_id}/adjudicate",
        headers=agent_headers,
        json={"review_status": "UNDER_REVIEW"},
    )
    rejected = client.patch(
        f"/api/v1/claims/{rejected_id}/adjudicate",
        headers=agent_headers,
        json={
            "review_status": "REJECTED",
            "reviewer_remarks": "Not covered",
        },
    )
    assert rejected.status_code == 200, rejected.json
    assert rejected.json["data"]["approved_amount"] == "0.00"
