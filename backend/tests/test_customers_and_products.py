from datetime import datetime, timezone
from uuid import UUID

import pytest

from app.extensions import db
from app.models import AuditLog, Customer, User
from app.models.enums import UserRole
from app.utils.security import hash_password, verify_activation_token


def _create_user(name, email, role, password="phase3-password"):
    user = User(
        name=name,
        email=email,
        role=role,
        password_hash=hash_password(password),
    )
    db.session.add(user)
    db.session.commit()
    return user


def _login(client, email, password="phase3-password"):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200, response.json
    return response.json["data"]["access_token"]


def _headers(token):
    return {"Authorization": f"Bearer {token}"}


def _customer_payload(email, **overrides):
    payload = {
        "name": "New Customer",
        "email": email,
        "phone": "555-0123",
        "address": "1 Main Street",
    }
    payload.update(overrides)
    return payload


def _product_payload(code="HEALTH-01", **overrides):
    payload = {
        "code": code,
        "name": "Health Plan",
        "policy_type": "HEALTH",
        "description": "Configured health plan",
        "coverage_amount": "500000.00",
        "base_premium": "12000.00",
        "duration_days": 365,
        "is_active": True,
    }
    payload.update(overrides)
    return payload


def test_agent_creates_customer_with_private_one_time_activation_and_activates(
    client, app
):
    agent = _create_user("Agent", "create-agent@example.test", UserRole.AGENT)
    token = _login(client, agent.email)

    created = client.post(
        "/api/v1/customers",
        headers=_headers(token),
        json=_customer_payload("  JANE@EXAMPLE.TEST "),
    )

    assert created.status_code == 201
    data = created.json["data"]
    customer_data = data["customer"]
    activation_code = data["activation_code"]
    assert customer_data["email"] == "jane@example.test"
    assert customer_data["assigned_agent_id"] == str(agent.id)
    assert "activation_code_hash" not in customer_data
    with app.app_context():
        customer = db.session.get(Customer, UUID(customer_data["id"]))
        assert customer.activation_code_hash != activation_code
        assert len(customer.activation_code_hash) == 64
        expires_at = customer.activation_expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        assert expires_at > datetime.now(timezone.utc)
        assert verify_activation_token(
            activation_code, customer.activation_code_hash
        )

    activated = client.post(
        "/api/v1/auth/activate",
        json={
            "email": "jane@example.test",
            "activation_code": activation_code,
            "password": "jane-customer-password",
        },
    )
    assert activated.status_code == 200
    replay = client.post(
        "/api/v1/auth/activate",
        json={
            "email": "jane@example.test",
            "activation_code": activation_code,
            "password": "another-customer-password",
        },
    )
    assert replay.status_code == 401


@pytest.mark.parametrize("collision", ["user", "customer"])
def test_staff_customer_creation_rejects_cross_table_email_collision(
    client, app, collision
):
    agent = _create_user(
        f"Agent {collision}", f"{collision}-agent@example.test", UserRole.AGENT
    )
    if collision == "user":
        _create_user("Existing User", "already-used@example.test", UserRole.ADMIN)
    else:
        with app.app_context():
            db.session.add(
                Customer(name="Existing Customer", email="already-used@example.test")
            )
            db.session.commit()

    response = client.post(
        "/api/v1/customers",
        headers=_headers(_login(client, agent.email)),
        json=_customer_payload("ALREADY-USED@example.test"),
    )

    assert response.status_code == 409


def test_agent_cannot_assign_customer_to_another_agent(client):
    agent_a = _create_user("Agent A", "agent-a@example.test", UserRole.AGENT)
    agent_b = _create_user("Agent B", "agent-b@example.test", UserRole.AGENT)
    response = client.post(
        "/api/v1/customers",
        headers=_headers(_login(client, agent_a.email)),
        json=_customer_payload(
            "wrong-owner@example.test", assigned_agent_id=str(agent_b.id)
        ),
    )

    assert response.status_code == 403


def test_activation_code_regeneration_invalidates_old_code_and_rejects_active_profile(
    client, app
):
    agent = _create_user("Rotation Agent", "rotation@example.test", UserRole.AGENT)
    headers = _headers(_login(client, agent.email))
    created = client.post(
        "/api/v1/customers",
        headers=headers,
        json=_customer_payload("rotate@example.test"),
    )
    customer_id = created.json["data"]["customer"]["id"]
    original_code = created.json["data"]["activation_code"]

    rotated = client.post(
        f"/api/v1/customers/{customer_id}/activation-code", headers=headers
    )
    assert rotated.status_code == 200
    new_code = rotated.json["data"]["activation_code"]
    assert new_code != original_code

    old_attempt = client.post(
        "/api/v1/auth/activate",
        json={
            "email": "rotate@example.test",
            "activation_code": original_code,
            "password": "rotate-customer-password",
        },
    )
    assert old_attempt.status_code == 401
    new_attempt = client.post(
        "/api/v1/auth/activate",
        json={
            "email": "rotate@example.test",
            "activation_code": new_code,
            "password": "rotate-customer-password",
        },
    )
    assert new_attempt.status_code == 200

    after_activation = client.post(
        f"/api/v1/customers/{customer_id}/activation-code", headers=headers
    )
    assert after_activation.status_code == 409

    with app.app_context():
        actions = db.session.execute(
            db.select(AuditLog.action).where(
            AuditLog.entity_id == UUID(customer_id)
            )
        ).scalars().all()
        assert "CUSTOMER_ACTIVATION_CODE_REGENERATED" in actions


def test_agent_portfolio_isolation_and_admin_visibility(client, app):
    agent_a = _create_user("Portfolio A", "portfolio-a@example.test", UserRole.AGENT)
    agent_b = _create_user("Portfolio B", "portfolio-b@example.test", UserRole.AGENT)
    admin = _create_user("Portfolio Admin", "portfolio-admin@example.test", UserRole.ADMIN)
    agent_a_headers = _headers(_login(client, agent_a.email))
    agent_b_headers = _headers(_login(client, agent_b.email))
    admin_headers = _headers(_login(client, admin.email))

    owned_by_b = client.post(
        "/api/v1/customers",
        headers=agent_b_headers,
        json=_customer_payload("b-customer@example.test"),
    ).json["data"]["customer"]
    unassigned = client.post(
        "/api/v1/customers",
        headers=admin_headers,
        json=_customer_payload("unassigned@example.test"),
    ).json["data"]["customer"]

    listed = client.get("/api/v1/customers", headers=agent_a_headers)
    assert listed.status_code == 200
    assert listed.json["meta"]["total"] == 0

    for customer_id in (owned_by_b["id"], unassigned["id"]):
        assert client.get(
            f"/api/v1/customers/{customer_id}", headers=agent_a_headers
        ).status_code == 404
        assert client.patch(
            f"/api/v1/customers/{customer_id}",
            headers=agent_a_headers,
            json={"name": "Unauthorized edit"},
        ).status_code == 404
        assert client.post(
            f"/api/v1/customers/{customer_id}/activation-code",
            headers=agent_a_headers,
        ).status_code == 404

    admin_list = client.get("/api/v1/customers", headers=admin_headers)
    assert admin_list.status_code == 200
    assert admin_list.json["meta"]["total"] == 2


def test_customer_list_search_filters_and_pagination(client):
    admin = _create_user("Search Admin", "search-admin@example.test", UserRole.ADMIN)
    headers = _headers(_login(client, admin.email))
    client.post(
        "/api/v1/customers",
        headers=headers,
        json=_customer_payload("rahul@example.test", name="Rahul Sharma"),
    )
    client.post(
        "/api/v1/customers",
        headers=headers,
        json=_customer_payload("ravi@example.test", name="Ravi Kumar"),
    )

    response = client.get(
        "/api/v1/customers?search=rahul&kyc_status=PENDING&page=1&per_page=1",
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json["meta"] == {
        "total": 1,
        "page": 1,
        "per_page": 1,
        "pages": 1,
    }
    assert response.json["data"][0]["email"] == "rahul@example.test"


def test_customer_can_read_only_own_profile(client):
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Self Profile",
            "email": "self-profile@example.test",
            "password": "customer-password",
        },
    )
    access_token = registered.json["data"]["access_token"]

    response = client.get(
        "/api/v1/customers/me", headers=_headers(access_token)
    )

    assert response.status_code == 200
    assert response.json["data"]["email"] == "self-profile@example.test"
    assert "activation_code_hash" not in response.json["data"]


def test_agent_can_update_kyc_but_cannot_reassign_customer(client, app):
    agent_a = _create_user("KYC Agent A", "kyc-agent-a@example.test", UserRole.AGENT)
    agent_b = _create_user("KYC Agent B", "kyc-agent-b@example.test", UserRole.AGENT)
    headers_a = _headers(_login(client, agent_a.email))
    customer = client.post(
        "/api/v1/customers",
        headers=headers_a,
        json=_customer_payload("kyc-customer@example.test"),
    ).json["data"]["customer"]

    verified = client.patch(
        f"/api/v1/customers/{customer['id']}",
        headers=headers_a,
        json={"kyc_status": "VERIFIED", "dob": "1990-01-02"},
    )
    assert verified.status_code == 200
    assert verified.json["data"]["kyc_status"] == "VERIFIED"
    assert verified.json["data"]["dob"] == "1990-01-02"

    forbidden_reassignment = client.patch(
        f"/api/v1/customers/{customer['id']}",
        headers=headers_a,
        json={"assigned_agent_id": str(agent_b.id)},
    )
    assert forbidden_reassignment.status_code == 403

    with app.app_context():
        audit = db.session.execute(
            db.select(AuditLog).where(
                AuditLog.action == "CUSTOMER_UPDATED",
                AuditLog.entity_id == UUID(customer["id"]),
            )
        ).scalar_one()
        assert audit.changes["kyc_status"] == {
            "before": "PENDING",
            "after": "VERIFIED",
        }
        assert audit.changes["dob"]["after"] == "1990-01-02"


def test_admin_can_assign_customer_to_active_agent(client):
    admin = _create_user("Assign Admin", "assign-admin@example.test", UserRole.ADMIN)
    agent = _create_user("Assignable Agent", "assign-agent@example.test", UserRole.AGENT)
    headers = _headers(_login(client, admin.email))
    created = client.post(
        "/api/v1/customers",
        headers=headers,
        json=_customer_payload("assign-me@example.test"),
    )

    assigned = client.patch(
        f"/api/v1/customers/{created.json['data']['customer']['id']}",
        headers=headers,
        json={"assigned_agent_id": str(agent.id)},
    )

    assert assigned.status_code == 200
    assert assigned.json["data"]["assigned_agent_id"] == str(agent.id)


def test_admin_product_crud_and_inactive_product_visibility(client):
    admin = _create_user("Product Admin", "product-admin@example.test", UserRole.ADMIN)
    agent = _create_user("Product Agent", "product-agent@example.test", UserRole.AGENT)
    registered = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Product Customer",
            "email": "product-customer@example.test",
            "password": "customer-password",
        },
    )
    admin_headers = _headers(_login(client, admin.email))
    agent_headers = _headers(_login(client, agent.email))
    customer_headers = _headers(registered.json["data"]["access_token"])

    created = client.post(
        "/api/v1/products",
        headers=admin_headers,
        json=_product_payload(),
    )
    inactive = client.post(
        "/api/v1/products",
        headers=admin_headers,
        json=_product_payload(
            "AUTO-01", name="Auto Plan", policy_type="AUTO", is_active=False
        ),
    )
    assert created.status_code == 201
    assert created.json["data"]["coverage_amount"] == "500000.00"
    assert inactive.status_code == 201

    updated = client.patch(
        f"/api/v1/products/{created.json['data']['id']}",
        headers=admin_headers,
        json={"base_premium": "12500.25", "description": "Updated plan"},
    )
    assert updated.status_code == 200
    assert updated.json["data"]["base_premium"] == "12500.25"

    for headers in (agent_headers, customer_headers):
        assert client.post(
            "/api/v1/products", headers=headers, json=_product_payload("NOPE")
        ).status_code == 403
        assert client.patch(
            f"/api/v1/products/{created.json['data']['id']}",
            headers=headers,
            json={"is_active": False},
        ).status_code == 403
        listing = client.get("/api/v1/products", headers=headers)
        assert listing.status_code == 200
        assert all(item["is_active"] for item in listing.json["data"])
        assert client.get(
            f"/api/v1/products/{inactive.json['data']['id']}", headers=headers
        ).status_code == 404

    admin_listing = client.get("/api/v1/products", headers=admin_headers)
    assert admin_listing.json["meta"]["total"] == 2
    inactive_listing = client.get(
        "/api/v1/products?is_active=false&policy_type=AUTO",
        headers=admin_headers,
    )
    assert inactive_listing.json["meta"]["total"] == 1
    assert inactive_listing.json["data"][0]["is_active"] is False


def test_product_code_conflict_and_currency_validation(client):
    admin = _create_user("Validation Admin", "validation-admin@example.test", UserRole.ADMIN)
    headers = _headers(_login(client, admin.email))
    first = client.post(
        "/api/v1/products", headers=headers, json=_product_payload()
    )
    assert first.status_code == 201

    duplicate = client.post(
        "/api/v1/products",
        headers=headers,
        json=_product_payload(" health-01 "),
    )
    invalid_scale = client.post(
        "/api/v1/products",
        headers=headers,
        json=_product_payload("BAD-SCALE", coverage_amount="10.999"),
    )
    invalid_amount = client.post(
        "/api/v1/products",
        headers=headers,
        json=_product_payload("ZERO", base_premium="0"),
    )

    assert duplicate.status_code == 409
    assert invalid_scale.status_code == 422
    assert invalid_amount.status_code == 422


def test_customer_and_product_query_bounds_are_validated(client):
    admin = _create_user("Bounds Admin", "bounds-admin@example.test", UserRole.ADMIN)
    headers = _headers(_login(client, admin.email))

    customers = client.get(
        "/api/v1/customers?per_page=101", headers=headers
    )
    products = client.get(
        "/api/v1/products?page=0", headers=headers
    )

    assert customers.status_code == 400
    assert products.status_code == 400
