from datetime import UTC, datetime, timedelta
from uuid import UUID

from app.extensions import db
from app.models import Customer, Document, Policy, User
from app.models.enums import KycStatus, UserRole
from app.services.policy_service import get_effective_status
from app.utils.security import hash_password

_PASSWORD = "v2-pdf-password"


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
    admin = _create_user("PDF Admin", "pdf-admin@example.test", UserRole.ADMIN)
    agent = _create_user("PDF Agent", "pdf-agent@example.test", UserRole.AGENT)
    other_agent = _create_user(
        "Other PDF Agent", "pdf-other-agent@example.test", UserRole.AGENT
    )
    customer_user = _create_user(
        "PDF Customer", "pdf-customer@example.test", UserRole.CUSTOMER
    )
    other_customer_user = _create_user(
        "Other PDF Customer",
        "pdf-other-customer@example.test",
        UserRole.CUSTOMER,
    )
    customer = Customer(
        user_id=customer_user.id,
        assigned_agent_id=agent.id,
        name=customer_user.name,
        email=customer_user.email,
        kyc_status=KycStatus.VERIFIED,
    )
    other_customer = Customer(
        user_id=other_customer_user.id,
        assigned_agent_id=other_agent.id,
        name=other_customer_user.name,
        email=other_customer_user.email,
        kyc_status=KycStatus.VERIFIED,
    )
    db.session.add_all([customer, other_customer])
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
            "code": "V2-PDF",
            "name": "PDF Health Plan",
            "policy_type": "HEALTH",
            "description": "PDF test plan",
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
        "customer": customer,
        "product": product.json["data"],
    }


def _issue_policy(client, world, customer=None, activate=False):
    customer = customer or world["customer"]
    response = client.post(
        "/api/v1/policies",
        headers=world["agent_headers"],
        json={
            "customer_id": str(customer.id),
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
        policy["payment_id"] = payment.json["data"]["id"]
    return policy


def _assert_pdf_response(response, filename):
    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    disposition = response.headers["Content-Disposition"]
    assert disposition.startswith("attachment;")
    assert filename in disposition
    assert response.data.startswith(b"%PDF-")


def test_policy_certificates_cover_allowed_states_and_write_nothing(
    client, app, tmp_path
):
    app.config["UPLOAD_DIR"] = tmp_path
    world = _world(client)

    active = _issue_policy(client, world, activate=True)
    endorsement = client.post(
        f"/api/v1/policies/{active['id']}/endorsements",
        headers=world["admin_headers"],
        json={
            "new_coverage_amount": "125000.00",
            "reason": "Certificate includes current endorsement",
        },
    )
    assert endorsement.status_code == 201, endorsement.json

    expired = _issue_policy(client, world, activate=True)
    expired_policy = db.session.get(Policy, UUID(expired["id"]))
    expired_policy.end_date = datetime.now(UTC) - timedelta(days=1)
    expired_policy.start_date = expired_policy.end_date - timedelta(
        days=expired_policy.duration_days
    )
    db.session.commit()

    cancelled = _issue_policy(client, world, activate=True)
    cancellation = client.post(
        f"/api/v1/policies/{cancelled['id']}/cancel",
        headers=world["admin_headers"],
        json={"cancellation_reason": "Customer requested cancellation"},
    )
    assert cancellation.status_code == 200, cancellation.json

    pending = _issue_policy(client, world)
    documents_before = db.session.scalar(
        db.select(db.func.count(Document.id))
    )
    for policy_id, expected_status in (
        (active["id"], "ACTIVE"),
        (expired["id"], "EXPIRED"),
        (cancelled["id"], "CANCELLED"),
    ):
        policy_record = db.session.get(Policy, UUID(policy_id))
        assert get_effective_status(policy_record) == expected_status
        response = client.get(
            f"/api/v1/policies/{policy_id}/certificate.pdf",
            headers=world["customer_headers"],
        )
        _assert_pdf_response(
            response, f"{policy_record.policy_number}-certificate.pdf"
        )

    rejected = client.get(
        f"/api/v1/policies/{pending['id']}/certificate.pdf",
        headers=world["customer_headers"],
    )
    assert rejected.status_code == 409
    assert db.session.scalar(db.select(db.func.count(Document.id))) == documents_before
    assert list(tmp_path.iterdir()) == []


def test_policy_certificate_uses_existing_policy_ownership_rules(client):
    world = _world(client)
    policy = _issue_policy(client, world, activate=True)
    url = f"/api/v1/policies/{policy['id']}/certificate.pdf"

    _assert_pdf_response(
        client.get(url, headers=world["customer_headers"]),
        f"{db.session.get(Policy, UUID(policy['id'])).policy_number}-certificate.pdf",
    )
    _assert_pdf_response(
        client.get(url, headers=world["agent_headers"]),
        f"{db.session.get(Policy, UUID(policy['id'])).policy_number}-certificate.pdf",
    )
    _assert_pdf_response(
        client.get(url, headers=world["admin_headers"]),
        f"{db.session.get(Policy, UUID(policy['id'])).policy_number}-certificate.pdf",
    )
    assert client.get(
        url, headers=world["other_agent_headers"]
    ).status_code == 404
    assert client.get(
        url, headers=world["other_customer_headers"]
    ).status_code == 404


def test_payment_receipt_pdf_requires_paid_payment_and_scopes_access(
    client, app, tmp_path
):
    app.config["UPLOAD_DIR"] = tmp_path
    world = _world(client)
    policy = _issue_policy(client, world)

    failed = client.post(
        f"/api/v1/payments/policies/{policy['id']}/execute",
        headers=world["customer_headers"],
        json={"outcome": "FAILED"},
    )
    assert failed.status_code == 201
    failed_pdf = client.get(
        f"/api/v1/payments/{failed.json['data']['id']}/receipt.pdf",
        headers=world["customer_headers"],
    )
    assert failed_pdf.status_code == 404

    paid = client.post(
        f"/api/v1/payments/policies/{policy['id']}/execute",
        headers=world["customer_headers"],
        json={"outcome": "SUCCESS"},
    )
    assert paid.status_code == 201
    payment_id = paid.json["data"]["id"]
    transaction_ref = paid.json["data"]["transaction_ref"]
    receipt_url = f"/api/v1/payments/{payment_id}/receipt.pdf"
    documents_before = db.session.scalar(
        db.select(db.func.count(Document.id))
    )

    for headers in (
        world["customer_headers"],
        world["agent_headers"],
        world["admin_headers"],
    ):
        response = client.get(receipt_url, headers=headers)
        _assert_pdf_response(response, f"{transaction_ref}-receipt.pdf")

    assert client.get(
        receipt_url, headers=world["other_agent_headers"]
    ).status_code == 404
    assert client.get(
        receipt_url, headers=world["other_customer_headers"]
    ).status_code == 404
    assert db.session.scalar(db.select(db.func.count(Document.id))) == documents_before
    assert list(tmp_path.iterdir()) == []
