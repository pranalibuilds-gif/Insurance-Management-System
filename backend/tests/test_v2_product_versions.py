from datetime import datetime, timedelta, timezone
from uuid import UUID

from app.extensions import db
from app.models import AuditLog, Customer, Policy, PolicyProductVersion, User
from app.models.enums import KycStatus, UserRole
from app.utils.security import hash_password

_PASSWORD = "v2-product-version-password"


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
    admin = _create_user("Version Admin", "version-admin@example.test", UserRole.ADMIN)
    agent = _create_user("Version Agent", "version-agent@example.test", UserRole.AGENT)
    customer_user = _create_user(
        "Version Customer", "version-customer@example.test", UserRole.CUSTOMER
    )
    customer = Customer(
        user_id=customer_user.id,
        assigned_agent_id=agent.id,
        name=customer_user.name,
        email=customer_user.email,
        kyc_status=KycStatus.VERIFIED,
    )
    db.session.add(customer)
    db.session.commit()

    admin_headers = _headers(client, admin.email)
    agent_headers = _headers(client, agent.email)
    customer_headers = _headers(client, customer_user.email)
    created = client.post(
        "/api/v1/products",
        headers=admin_headers,
        json={
            "code": "V2-HEALTH",
            "name": "Versioned Health",
            "policy_type": "HEALTH",
            "description": "Phase 1 version test",
            "coverage_amount": "100000.00",
            "base_premium": "1200.00",
            "duration_days": 365,
        },
    )
    assert created.status_code == 201, created.json
    return {
        "admin_headers": admin_headers,
        "agent_headers": agent_headers,
        "customer_headers": customer_headers,
        "customer": customer,
        "product": created.json["data"],
    }


def test_commercial_update_creates_version_and_keeps_existing_policy_pinned(client):
    world = _world(client)
    issued = client.post(
        "/api/v1/policies",
        headers=world["agent_headers"],
        json={
            "customer_id": str(world["customer"].id),
            "product_id": world["product"]["id"],
        },
    )
    assert issued.status_code == 201, issued.json
    old_policy = issued.json["data"]
    assert old_policy["product_version_number"] == 1

    updated = client.patch(
        f"/api/v1/products/{world['product']['id']}",
        headers=world["admin_headers"],
        json={"coverage_amount": "150000.00", "base_premium": "1500.00"},
    )
    assert updated.status_code == 200, updated.json

    issued_v2 = client.post(
        "/api/v1/policies",
        headers=world["agent_headers"],
        json={
            "customer_id": str(world["customer"].id),
            "product_id": world["product"]["id"],
        },
    )
    assert issued_v2.status_code == 201, issued_v2.json
    assert issued_v2.json["data"]["product_version_number"] == 2
    assert issued_v2.json["data"]["coverage_amount"] == "150000.00"

    versions = client.get(
        f"/api/v1/products/{world['product']['id']}/versions",
        headers=world["customer_headers"],
    )
    assert versions.status_code == 200, versions.json
    assert [version["version_number"] for version in versions.json["data"]] == [1, 2]
    assert [version["is_current"] for version in versions.json["data"]] == [
        False,
        True,
    ]

    unchanged = client.get(
        f"/api/v1/policies/{old_policy['id']}",
        headers=world["customer_headers"],
    )
    assert unchanged.status_code == 200
    assert unchanged.json["data"]["product_version_id"] == old_policy[
        "product_version_id"
    ]
    assert unchanged.json["data"]["product_version_number"] == 1
    assert unchanged.json["data"]["coverage_amount"] == "100000.00"

    audit = db.session.execute(
        db.select(AuditLog).where(
            AuditLog.action == "POLICY_PRODUCT_UPDATED",
            AuditLog.entity_id == UUID(world["product"]["id"]),
        )
    ).scalar_one()
    assert audit.changes["version_number"] == {"before": 1, "after": 2}


def test_descriptive_and_noop_commercial_updates_do_not_create_versions(client):
    world = _world(client)
    product_id = world["product"]["id"]

    descriptive = client.patch(
        f"/api/v1/products/{product_id}",
        headers=world["admin_headers"],
        json={"name": "Renamed Health", "description": "Updated description"},
    )
    assert descriptive.status_code == 200
    noop = client.patch(
        f"/api/v1/products/{product_id}",
        headers=world["admin_headers"],
        json={"coverage_amount": "100000.00"},
    )
    assert noop.status_code == 200

    versions = client.get(
        f"/api/v1/products/{product_id}/versions",
        headers=world["agent_headers"],
    )
    assert versions.status_code == 200
    assert len(versions.json["data"]) == 1
    assert versions.json["data"][0]["is_current"] is True


def test_issue_and_renewal_bind_to_current_product_version(client):
    world = _world(client)
    product_id = world["product"]["id"]
    original = client.post(
        "/api/v1/policies",
        headers=world["agent_headers"],
        json={
            "customer_id": str(world["customer"].id),
            "product_id": product_id,
        },
    )
    assert original.status_code == 201, original.json
    original_policy = original.json["data"]

    payment = client.post(
        f"/api/v1/payments/policies/{original_policy['id']}/execute",
        headers=world["customer_headers"],
        json={"outcome": "SUCCESS"},
    )
    assert payment.status_code == 201, payment.json

    update = client.patch(
        f"/api/v1/products/{product_id}",
        headers=world["admin_headers"],
        json={"base_premium": "1800.00", "duration_days": 730},
    )
    assert update.status_code == 200

    policy = db.session.get(Policy, UUID(original_policy["id"]))
    policy.end_date = datetime.now(timezone.utc) - timedelta(days=1)
    policy.start_date = policy.end_date - timedelta(days=policy.duration_days)
    db.session.commit()

    renewed = client.post(
        f"/api/v1/policies/{original_policy['id']}/renew",
        headers=world["customer_headers"],
    )
    assert renewed.status_code == 201, renewed.json
    assert renewed.json["data"]["product_version_number"] == 2
    assert renewed.json["data"]["premium_amount"] == "1800.00"
    assert renewed.json["data"]["duration_days"] == 730
    assert renewed.json["data"]["product_version_id"] != original_policy[
        "product_version_id"
    ]

    current_versions = db.session.execute(
        db.select(PolicyProductVersion).where(
            PolicyProductVersion.product_id == UUID(product_id),
            PolicyProductVersion.is_current.is_(True),
        )
    ).scalars().all()
    assert len(current_versions) == 1
    assert current_versions[0].version_number == 2


def test_inactive_product_versions_are_hidden_from_non_admins(client):
    world = _world(client)
    product_id = world["product"]["id"]
    inactive = client.patch(
        f"/api/v1/products/{product_id}",
        headers=world["admin_headers"],
        json={"is_active": False},
    )
    assert inactive.status_code == 200

    assert client.get(
        f"/api/v1/products/{product_id}/versions",
        headers=world["customer_headers"],
    ).status_code == 404
    admin_versions = client.get(
        f"/api/v1/products/{product_id}/versions",
        headers=world["admin_headers"],
    )
    assert admin_versions.status_code == 200
    assert len(admin_versions.json["data"]) == 1
