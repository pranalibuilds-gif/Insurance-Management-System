import json
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from flask_jwt_extended import decode_token

from app.extensions import db
from app.models import AuditLog, Customer, User
from app.models.enums import UserRole
from app.services.audit_service import AuditService, redact_sensitive_data
from app.utils.security import (
    generate_activation_token,
    hash_activation_token,
    hash_password,
)


def _create_user(name, email, role, password="correct-horse-1", is_active=True):
    user = User(
        name=name,
        email=email,
        role=role,
        password_hash=hash_password(password),
        is_active=is_active,
    )
    db.session.add(user)
    db.session.commit()
    return user


def _login(client, email, password="correct-horse-1"):
    response = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
    )
    assert response.status_code == 200
    return response.json["data"]


def _bearer(access_token):
    return {"Authorization": f"Bearer {access_token}"}


def test_registration_creates_user_customer_tokens_and_safe_audit(client, app):
    response = client.post(
        "/api/v1/auth/register",
        json={
            "name": "  Riley Customer ",
            "email": " Riley@Example.Test ",
            "password": "customer-password-1",
            "phone": "555-0101",
        },
    )

    assert response.status_code == 201
    data = response.json["data"]
    assert data["user"]["name"] == "Riley Customer"
    assert data["user"]["email"] == "riley@example.test"
    assert "password_hash" not in data["user"]
    assert data["access_token"]
    assert data["refresh_token"]

    with app.app_context():
        user = db.session.execute(
            db.select(User).where(User.email == "riley@example.test")
        ).scalar_one()
        customer = db.session.execute(
            db.select(Customer).where(Customer.email == "riley@example.test")
        ).scalar_one()
        audit = db.session.execute(
            db.select(AuditLog).where(AuditLog.action == "CUSTOMER_REGISTERED")
        ).scalar_one()
        assert customer.user_id == user.id
        assert user.role is UserRole.CUSTOMER
        serialized_audit = json.dumps(audit.changes)
        assert "customer-password-1" not in serialized_audit
        assert user.password_hash not in serialized_audit


def test_registration_rejects_existing_user_email(client):
    _create_user("Existing", "taken@example.test", UserRole.AGENT)

    response = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Duplicate",
            "email": "TAKEN@example.test",
            "password": "customer-password-1",
        },
    )

    assert response.status_code == 409


def test_registration_routes_unlinked_customer_to_activation(client, app):
    with app.app_context():
        db.session.add(Customer(name="Invited", email="invited@example.test"))
        db.session.commit()

    response = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Invited",
            "email": "INVITED@example.test",
            "password": "customer-password-1",
        },
    )

    assert response.status_code == 409
    assert "activation" in response.json["error"]["message"].lower()


def test_login_success_and_invalid_credentials_are_generic(client):
    _create_user("Active", "active@example.test", UserRole.CUSTOMER)

    success = client.post(
        "/api/v1/auth/login",
        json={"email": " ACTIVE@example.test ", "password": "correct-horse-1"},
    )
    missing = client.post(
        "/api/v1/auth/login",
        json={"email": "missing@example.test", "password": "wrong-password"},
    )
    wrong = client.post(
        "/api/v1/auth/login",
        json={"email": "active@example.test", "password": "wrong-password"},
    )

    assert success.status_code == 200
    assert missing.status_code == wrong.status_code == 401
    assert missing.json == wrong.json


def test_inactive_user_cannot_login_or_use_an_existing_access_token(client):
    user = _create_user(
        "Inactive", "inactive@example.test", UserRole.CUSTOMER, is_active=False
    )

    login_response = client.post(
        "/api/v1/auth/login",
        json={"email": user.email, "password": "correct-horse-1"},
    )
    assert login_response.status_code == 401

    active_user = _create_user("Soon inactive", "soon@example.test", UserRole.CUSTOMER)
    old_session = _login(client, active_user.email)
    active_user.is_active = False
    db.session.commit()

    protected = client.get(
        "/api/v1/auth/me", headers=_bearer(old_session["access_token"])
    )
    assert protected.status_code == 403


def test_refresh_endpoint_returns_access_token(client):
    _create_user("Refresh", "refresh@example.test", UserRole.CUSTOMER)
    session = _login(client, "refresh@example.test")

    response = client.post(
        "/api/v1/auth/refresh",
        headers=_bearer(session["refresh_token"]),
    )

    assert response.status_code == 200
    access_token = response.json["data"]["access_token"]
    assert client.get("/api/v1/auth/me", headers=_bearer(access_token)).status_code == 200


def test_jwt_tokens_carry_current_role_and_email_claims(client, app):
    _create_user("Claims", "claims@example.test", UserRole.AGENT)
    session = _login(client, "claims@example.test")

    with app.app_context():
        access_claims = decode_token(session["access_token"])
        refresh_claims = decode_token(session["refresh_token"])

    for claims in (access_claims, refresh_claims):
        assert claims["role"] == "AGENT"
        assert claims["email"] == "claims@example.test"


def _create_activation_customer(email, *, expires_at=None):
    activation_code = generate_activation_token()
    customer = Customer(
        name="Invited Customer",
        email=email,
        activation_code_hash=hash_activation_token(activation_code),
        activation_expires_at=expires_at or datetime.now(timezone.utc) + timedelta(hours=48),
    )
    db.session.add(customer)
    db.session.commit()
    return activation_code, customer.id


def test_activation_links_account_clears_token_and_rejects_replay(client, app):
    with app.app_context():
        activation_code, customer_id = _create_activation_customer(
            "activate@example.test"
        )

    payload = {
        "email": " ACTIVATE@example.test ",
        "activation_code": activation_code,
        "password": "new-customer-password",
    }
    response = client.post("/api/v1/auth/activate", json=payload)

    assert response.status_code == 200
    assert response.json["data"]["user"]["role"] == "CUSTOMER"
    with app.app_context():
        customer = db.session.get(Customer, customer_id)
        assert customer.user_id is not None
        assert customer.activation_code_hash is None
        assert customer.activation_expires_at is None
    replay = client.post("/api/v1/auth/activate", json=payload)
    assert replay.status_code == 401


@pytest.mark.parametrize("failure", ["wrong", "expired"])
def test_activation_rejects_wrong_or_expired_code(client, app, failure):
    with app.app_context():
        expired_at = (
            datetime.now(timezone.utc) - timedelta(seconds=1)
            if failure == "expired"
            else None
        )
        activation_code, _ = _create_activation_customer(
            f"{failure}@example.test", expires_at=expired_at
        )

    payload = {
        "email": f"{failure}@example.test",
        "activation_code": (
            "not-the-code" if failure == "wrong" else activation_code
        ),
        "password": "new-customer-password",
    }
    response = client.post("/api/v1/auth/activate", json=payload)

    assert response.status_code == 401
    assert response.json["error"]["message"] == (
        "The activation details are invalid or expired."
    )


def test_admin_can_create_staff_and_deactivate_account(client, app):
    _create_user("Admin", "admin@example.test", UserRole.ADMIN)
    admin_session = _login(client, "admin@example.test")
    headers = _bearer(admin_session["access_token"])

    created = client.post(
        "/api/v1/users",
        headers=headers,
        json={
            "name": "New Agent",
            "email": " NEW.AGENT@example.test ",
            "password": "new-agent-password",
            "role": "AGENT",
        },
    )
    assert created.status_code == 201
    agent = created.json["data"]
    assert agent["email"] == "new.agent@example.test"
    assert "password_hash" not in agent

    deactivated = client.patch(
        f"/api/v1/users/{agent['id']}/status",
        headers=headers,
        json={"is_active": False},
    )
    assert deactivated.status_code == 200
    assert deactivated.json["data"]["is_active"] is False
    assert client.post(
        "/api/v1/auth/login",
        json={
            "email": "new.agent@example.test",
            "password": "new-agent-password",
        },
    ).status_code == 401
    with app.app_context():
        actions = db.session.execute(
            db.select(AuditLog.action).where(
                AuditLog.entity_id == UUID(agent["id"])
            )
        ).scalars().all()
        assert set(actions) == {"STAFF_USER_CREATED", "USER_STATUS_CHANGED"}


@pytest.mark.parametrize("collision", ["user", "customer"])
def test_admin_staff_creation_rejects_cross_table_email_collision(
    client, app, collision
):
    _create_user("Admin", f"{collision}-admin@example.test", UserRole.ADMIN)
    if collision == "user":
        _create_user("Existing Agent", "collision@example.test", UserRole.AGENT)
    else:
        with app.app_context():
            db.session.add(
                Customer(name="Existing Customer", email="collision@example.test")
            )
            db.session.commit()
    session = _login(client, f"{collision}-admin@example.test")

    response = client.post(
        "/api/v1/users",
        headers=_bearer(session["access_token"]),
        json={
            "name": "Duplicate Agent",
            "email": "COLLISION@example.test",
            "password": "new-agent-password",
            "role": "AGENT",
        },
    )

    assert response.status_code == 409


def test_admin_cannot_deactivate_self(client):
    admin = _create_user("Admin", "self@example.test", UserRole.ADMIN)
    session = _login(client, admin.email)

    response = client.patch(
        f"/api/v1/users/{admin.id}/status",
        headers=_bearer(session["access_token"]),
        json={"is_active": False},
    )

    assert response.status_code == 409


def test_non_admin_is_forbidden_from_user_management(client):
    _create_user("Customer", "customer@example.test", UserRole.CUSTOMER)
    session = _login(client, "customer@example.test")

    response = client.get("/api/v1/users", headers=_bearer(session["access_token"]))

    assert response.status_code == 403


def test_user_list_is_paginated_and_admin_only(client):
    _create_user("Admin", "list-admin@example.test", UserRole.ADMIN)
    _create_user("Agent", "list-agent@example.test", UserRole.AGENT)
    session = _login(client, "list-admin@example.test")

    response = client.get(
        "/api/v1/users?page=1&per_page=1&role=AGENT",
        headers=_bearer(session["access_token"]),
    )

    assert response.status_code == 200
    assert response.json["meta"] == {
        "page": 1,
        "per_page": 1,
        "total": 1,
        "pages": 1,
    }
    assert response.json["data"][0]["role"] == "AGENT"


def test_audit_redacts_nested_secrets_without_committing(app):
    payload = {
        "password": "plain-password",
        "nested": [
            {"activation_code_hash": "digest"},
            {"refreshToken": "jwt", "safe": "visible"},
        ],
        "api_secret": "secret-value",
    }

    redacted = redact_sensitive_data(payload)
    assert redacted == {
        "password": "[REDACTED]",
        "nested": [
            {"activation_code_hash": "[REDACTED]"},
            {"refreshToken": "[REDACTED]", "safe": "visible"},
        ],
        "api_secret": "[REDACTED]",
    }

    with app.app_context():
        entity_id = uuid4()
        entry = AuditService.log(
            action="TEST",
            entity_type="User",
            entity_id=entity_id,
            changes=payload,
        )
        assert entry in db.session.new
        db.session.commit()
        saved = db.session.get(AuditLog, entry.id)
        serialized = json.dumps(saved.changes)
        assert "plain-password" not in serialized
        assert "digest" not in serialized
        assert "jwt" not in serialized
        assert "secret-value" not in serialized


def test_registration_rejects_invalid_password_and_staff_role(client):
    short_password = client.post(
        "/api/v1/auth/register",
        json={
            "name": "Short",
            "email": "short@example.test",
            "password": "short",
        },
    )
    assert short_password.status_code == 422

    admin = _create_user("Admin", "schema-admin@example.test", UserRole.ADMIN)
    session = _login(client, admin.email)
    forbidden_role = client.post(
        "/api/v1/users",
        headers=_bearer(session["access_token"]),
        json={
            "name": "Customer",
            "email": "not-staff@example.test",
            "password": "valid-password",
            "role": "CUSTOMER",
        },
    )
    assert forbidden_role.status_code == 422


def test_passwords_longer_than_bcrypt_limit_are_supported():
    from app.utils.security import verify_password

    password = "a" * 100
    password_hash = hash_password(password)

    assert verify_password(password_hash, password)
    assert not verify_password(password_hash, password[:-1] + "b")
