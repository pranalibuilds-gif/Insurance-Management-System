import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import StringIO
from uuid import UUID

import pytest
from marshmallow import ValidationError

from app.extensions import db
from app.models import Claim, Customer, Policy, PremiumPayment, User
from app.models.enums import KycStatus, UserRole
from app.schemas.report_schema import (
    CSVExportQuerySchema,
    sanitize_csv_cell,
)
from app.utils.security import hash_password

_PASSWORD = "v2-csv-password"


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
    admin = _create_user("CSV Admin", "csv-admin@example.test", UserRole.ADMIN)
    agent_a = _create_user("CSV Agent A", "csv-agent-a@example.test", UserRole.AGENT)
    agent_b = _create_user("CSV Agent B", "csv-agent-b@example.test", UserRole.AGENT)
    user_a = _create_user("CSV Customer A", "csv-customer-a@example.test", UserRole.CUSTOMER)
    user_b = _create_user("CSV Customer B", "csv-customer-b@example.test", UserRole.CUSTOMER)
    customer_a = Customer(
        user_id=user_a.id,
        assigned_agent_id=agent_a.id,
        name=user_a.name,
        email=user_a.email,
        kyc_status=KycStatus.VERIFIED,
    )
    customer_b = Customer(
        user_id=user_b.id,
        assigned_agent_id=agent_b.id,
        name=user_b.name,
        email=user_b.email,
        kyc_status=KycStatus.VERIFIED,
    )
    db.session.add_all([customer_a, customer_b])
    db.session.commit()
    world = {
        "admin": admin,
        "agent_a": agent_a,
        "agent_b": agent_b,
        "user_a": user_a,
        "user_b": user_b,
        "customer_a": customer_a,
        "customer_b": customer_b,
        "admin_headers": _headers(client, admin.email),
        "agent_a_headers": _headers(client, agent_a.email),
        "agent_b_headers": _headers(client, agent_b.email),
        "customer_a_headers": _headers(client, user_a.email),
        "customer_b_headers": _headers(client, user_b.email),
    }
    product = client.post(
        "/api/v1/products",
        headers=world["admin_headers"],
        json={
            "code": "V2-CSV",
            "name": "CSV Test Plan",
            "policy_type": "HEALTH",
            "description": "CSV export test plan",
            "coverage_amount": "100000.00",
            "base_premium": "1200.00",
            "duration_days": 365,
        },
    )
    assert product.status_code == 201, product.json
    world["product"] = product.json["data"]
    return world


def _issue_policy(client, world, customer_key, agent_key):
    response = client.post(
        "/api/v1/policies",
        headers=world[f"{agent_key}_headers"],
        json={
            "customer_id": str(world[customer_key].id),
            "product_id": world["product"]["id"],
        },
    )
    assert response.status_code == 201, response.json
    return response.json["data"]


def _execute_payment(client, world, policy, customer_key, outcome):
    response = client.post(
        f"/api/v1/payments/policies/{policy['id']}/execute",
        headers=world[f"{customer_key}_headers"],
        json={"outcome": outcome},
    )
    assert response.status_code == 201, response.json
    return db.session.get(PremiumPayment, UUID(response.json["data"]["id"]))


def _create_claim(client, world, policy, customer_key, claimed_amount="250.00"):
    response = client.post(
        "/api/v1/claims",
        headers=world[f"{customer_key}_headers"],
        json={
            "policy_id": policy["id"],
            "incident_at": datetime.now(timezone.utc).isoformat(),
            "claimed_amount": claimed_amount,
            "reason": "Export claim",
        },
    )
    assert response.status_code == 201, response.json
    return db.session.get(Claim, UUID(response.json["data"]["id"]))


def _csv_rows(response):
    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    assert response.headers["Content-Type"] == "text/csv; charset=utf-8"
    assert "attachment;" in response.headers["Content-Disposition"]
    return list(csv.DictReader(StringIO(response.get_data(as_text=True))))


def test_export_rbac_and_agent_scopes_for_payments_and_claims(client):
    world = _world(client)
    paid_policy_a = _issue_policy(client, world, "customer_a", "agent_a")
    paid_a = _execute_payment(
        client, world, paid_policy_a, "customer_a", "SUCCESS"
    )
    failed_policy_b = _issue_policy(client, world, "customer_b", "agent_b")
    failed_b = _execute_payment(
        client, world, failed_policy_b, "customer_b", "FAILED"
    )
    claim_a = _create_claim(client, world, paid_policy_a, "customer_a")
    claim_b = _create_claim(client, world, paid_policy_a, "customer_a")
    reassigned = client.post(
        f"/api/v1/claims/{claim_b.id}/reassign",
        headers=world["admin_headers"],
        json={"assigned_agent_id": str(world["agent_b"].id)},
    )
    assert reassigned.status_code == 200, reassigned.json

    payments_url = "/api/v1/reports/exports/payments.csv"
    admin_payments = _csv_rows(
        client.get(payments_url, headers=world["admin_headers"])
    )
    agent_a_payments = _csv_rows(
        client.get(payments_url, headers=world["agent_a_headers"])
    )
    agent_b_payments = _csv_rows(
        client.get(payments_url, headers=world["agent_b_headers"])
    )
    assert {row["transaction_ref"] for row in admin_payments} == {
        paid_a.transaction_ref,
        failed_b.transaction_ref,
    }
    assert {row["transaction_ref"] for row in agent_a_payments} == {
        paid_a.transaction_ref
    }
    assert {row["transaction_ref"] for row in agent_b_payments} == {
        failed_b.transaction_ref
    }
    assert client.get(
        payments_url, headers=world["customer_a_headers"]
    ).status_code == 403

    claims_url = "/api/v1/reports/exports/claims.csv"
    admin_claims = _csv_rows(
        client.get(claims_url, headers=world["admin_headers"])
    )
    agent_a_claims = _csv_rows(
        client.get(claims_url, headers=world["agent_a_headers"])
    )
    agent_b_claims = _csv_rows(
        client.get(claims_url, headers=world["agent_b_headers"])
    )
    assert {row["claim_number"] for row in admin_claims} == {
        claim_a.claim_number,
        claim_b.claim_number,
    }
    assert {row["claim_number"] for row in agent_a_claims} == {
        claim_a.claim_number,
        claim_b.claim_number,
    }
    assert {row["claim_number"] for row in agent_b_claims} == {
        claim_b.claim_number
    }
    assert client.get(
        claims_url, headers=world["customer_a_headers"]
    ).status_code == 403


def test_canonical_payment_and_claim_timestamp_filters(client):
    world = _world(client)
    old_paid_policy = _issue_policy(client, world, "customer_a", "agent_a")
    old_paid = _execute_payment(
        client, world, old_paid_policy, "customer_a", "SUCCESS"
    )
    current_paid_policy = _issue_policy(client, world, "customer_a", "agent_a")
    current_paid = _execute_payment(
        client, world, current_paid_policy, "customer_a", "SUCCESS"
    )
    current_failed_policy = _issue_policy(client, world, "customer_b", "agent_b")
    current_failed = _execute_payment(
        client, world, current_failed_policy, "customer_b", "FAILED"
    )
    old_failed_policy = _issue_policy(client, world, "customer_b", "agent_b")
    old_failed = _execute_payment(
        client, world, old_failed_policy, "customer_b", "FAILED"
    )

    today = datetime.now(timezone.utc)
    old_paid.payment_date = today - timedelta(days=40)
    current_paid.payment_date = today
    current_paid.created_at = today - timedelta(days=40)
    current_failed.payment_date = today - timedelta(days=40)
    current_failed.created_at = today
    old_failed.payment_date = today
    old_failed.created_at = today - timedelta(days=40)

    old_claim_policy = _issue_policy(client, world, "customer_a", "agent_a")
    _execute_payment(client, world, old_claim_policy, "customer_a", "SUCCESS")
    current_claim_policy = _issue_policy(client, world, "customer_a", "agent_a")
    _execute_payment(client, world, current_claim_policy, "customer_a", "SUCCESS")
    old_claim = _create_claim(client, world, old_claim_policy, "customer_a")
    current_claim = _create_claim(client, world, current_claim_policy, "customer_a")
    for payment in db.session.execute(
        db.select(PremiumPayment).where(
            PremiumPayment.policy_id.in_(
                (
                    UUID(old_claim_policy["id"]),
                    UUID(current_claim_policy["id"]),
                )
            )
        )
    ).scalars():
        payment.payment_date = today - timedelta(days=40)
    old_claim.created_at = today - timedelta(days=40)
    current_claim.created_at = today
    db.session.commit()

    from_date = (today - timedelta(days=2)).date().isoformat()
    to_date = today.date().isoformat()
    base_url = (
        f"/api/v1/reports/exports/payments.csv?"
        f"from_date={from_date}&to_date={to_date}"
    )
    all_payments = _csv_rows(
        client.get(base_url, headers=world["admin_headers"])
    )
    assert {row["transaction_ref"] for row in all_payments} == {
        current_paid.transaction_ref,
        current_failed.transaction_ref,
    }
    paid_rows = _csv_rows(
        client.get(
            base_url + "&payment_status=PAID",
            headers=world["admin_headers"],
        )
    )
    failed_rows = _csv_rows(
        client.get(
            base_url + "&payment_status=FAILED",
            headers=world["admin_headers"],
        )
    )
    assert [row["transaction_ref"] for row in paid_rows] == [
        current_paid.transaction_ref
    ]
    assert [row["transaction_ref"] for row in failed_rows] == [
        current_failed.transaction_ref
    ]

    claims = _csv_rows(
        client.get(
            f"/api/v1/reports/exports/claims.csv?"
            f"from_date={from_date}&to_date={to_date}",
            headers=world["admin_headers"],
        )
    )
    assert [row["claim_number"] for row in claims] == [
        current_claim.claim_number
    ]


def test_export_dates_default_and_invalid_ranges_return_422(client):
    world = _world(client)
    paid_policy = _issue_policy(client, world, "customer_a", "agent_a")
    payment = _execute_payment(
        client, world, paid_policy, "customer_a", "SUCCESS"
    )
    now = datetime.now(timezone.utc)
    payment.payment_date = now - timedelta(days=31)
    db.session.commit()

    default_rows = _csv_rows(
        client.get(
            "/api/v1/reports/exports/payments.csv",
            headers=world["admin_headers"],
        )
    )
    assert default_rows == []

    excessive = client.get(
        "/api/v1/reports/exports/payments.csv?"
        "from_date=2024-01-01&to_date=2025-01-02",
        headers=world["admin_headers"],
    )
    inverted = client.get(
        "/api/v1/reports/exports/claims.csv?"
        "from_date=2025-01-02&to_date=2025-01-01",
        headers=world["admin_headers"],
    )
    assert excessive.status_code == 422
    assert inverted.status_code == 422

    defaults = CSVExportQuerySchema().load({})
    assert (defaults["to_date"] - defaults["from_date"]).days == 30
    with pytest.raises(ValidationError):
        CSVExportQuerySchema().load(
            {"from_date": "2024-01-01", "to_date": "2025-01-02"}
        )


def test_csv_sanitizes_formula_strings_but_preserves_numeric_cells(client):
    world = _world(client)
    policy = _issue_policy(client, world, "customer_a", "agent_a")
    payment = _execute_payment(client, world, policy, "customer_a", "SUCCESS")
    claim = _create_claim(client, world, policy, "customer_a")

    customer = world["customer_a"]
    customer.name = " =CMD('danger')"
    policy_record = db.session.get(Policy, UUID(policy["id"]))
    policy_record.policy_number = "@SUM(1,2)"
    payment.amount = Decimal("12000.00")
    claim.claim_number = "-alert"
    claim.claimed_amount = Decimal("12000.00")
    claim.reason = "+1, not a formula"
    db.session.commit()

    payment_row = _csv_rows(
        client.get(
            "/api/v1/reports/exports/payments.csv",
            headers=world["admin_headers"],
        )
    )[0]
    assert payment_row["customer_name"] == "' =CMD('danger')"
    assert payment_row["policy_number"] == "'@SUM(1,2)"
    assert payment_row["amount_inr"] == "12000.00"

    claim_row = _csv_rows(
        client.get(
            "/api/v1/reports/exports/claims.csv",
            headers=world["admin_headers"],
        )
    )[0]
    assert claim_row["claim_number"] == "'-alert"
    assert claim_row["reason"] == "'+1, not a formula"
    assert claim_row["claimed_amount_inr"] == "12000.00"
    assert sanitize_csv_cell(Decimal("12000.00")) == Decimal("12000.00")
    assert sanitize_csv_cell("  @SUM(1,2)") == "'  @SUM(1,2)"
    assert sanitize_csv_cell("\t=1+1") == "'\t=1+1"
