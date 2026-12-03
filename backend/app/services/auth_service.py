from datetime import datetime, timedelta, timezone

from flask_jwt_extended import create_access_token, create_refresh_token
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Customer, User
from app.models.enums import UserRole
from app.services.audit_service import AuditService
from app.services.identity_service import lock_email
from app.utils.errors import ConflictError, UnauthorizedError
from app.utils.security import (
    hash_password,
    normalize_email,
    verify_activation_token,
    verify_password,
)

_INVALID_CREDENTIALS = "Invalid email or password."
_INVALID_ACTIVATION = "The activation details are invalid or expired."


def _issue_tokens(user: User) -> dict[str, str]:
    claims = {"role": user.role.value, "email": user.email}
    identity = str(user.id)
    return {
        "access_token": create_access_token(
            identity=identity, additional_claims=claims
        ),
        "refresh_token": create_refresh_token(
            identity=identity, additional_claims=claims
        ),
    }


def register_customer(data: dict) -> tuple[User, dict[str, str]]:
    email = normalize_email(data["email"])
    try:
        lock_email(email)
        if db.session.execute(select(User.id).where(User.email == email)).first():
            raise ConflictError("An account with this email already exists.")

        customer = db.session.execute(
            select(Customer).where(Customer.email == email)
        ).scalar_one_or_none()
        if customer is not None:
            if customer.user_id is None:
                raise ConflictError(
                    "A customer profile already exists for this email. "
                    "Use the staff-provided activation code at /activate."
                )
            raise ConflictError("A customer profile with this email already exists.")

        user = User(
            name=data["name"].strip(),
            email=email,
            password_hash=hash_password(data["password"]),
            role=UserRole.CUSTOMER,
        )
        db.session.add(user)
        db.session.flush()
        customer = Customer(
            user_id=user.id,
            name=data["name"].strip(),
            email=email,
            dob=data.get("dob"),
            phone=data.get("phone"),
            address=data.get("address"),
        )
        db.session.add(customer)
        db.session.flush()
        AuditService.log(
            action="CUSTOMER_REGISTERED",
            entity_type="Customer",
            entity_id=customer.id,
            changes={"email": email, "role": user.role.value},
            actor_user=user,
        )
        tokens = _issue_tokens(user)
        db.session.commit()
        return user, tokens
    except IntegrityError as error:
        db.session.rollback()
        raise ConflictError(
            "An account or customer profile with this email already exists."
        ) from error
    except Exception:
        db.session.rollback()
        raise


def login_user(email: str, password: str) -> tuple[User, dict[str, str]]:
    normalized_email = normalize_email(email)
    user = db.session.execute(
        select(User).where(User.email == normalized_email)
    ).scalar_one_or_none()
    if (
        user is None
        or not user.is_active
        or not verify_password(user.password_hash, password)
    ):
        raise UnauthorizedError(_INVALID_CREDENTIALS)
    return user, _issue_tokens(user)


def activate_customer(
    email: str, activation_code: str, password: str
) -> tuple[User, dict[str, str]]:
    normalized_email = normalize_email(email)
    try:
        lock_email(normalized_email)
        customer = db.session.execute(
            select(Customer)
            .where(Customer.email == normalized_email)
            .with_for_update()
        ).scalar_one_or_none()
        now = datetime.now(timezone.utc)
        expires_at = customer.activation_expires_at if customer is not None else None
        if expires_at is not None and expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)

        if (
            customer is None
            or customer.user_id is not None
            or customer.activation_code_hash is None
            or expires_at is None
            or now >= expires_at
            or not verify_activation_token(
                activation_code, customer.activation_code_hash
            )
        ):
            raise UnauthorizedError(_INVALID_ACTIVATION)

        user = User(
            name=customer.name,
            email=normalized_email,
            password_hash=hash_password(password),
            role=UserRole.CUSTOMER,
        )
        db.session.add(user)
        db.session.flush()
        customer.user_id = user.id
        customer.activation_code_hash = None
        customer.activation_expires_at = None
        AuditService.log(
            action="CUSTOMER_ACTIVATED",
            entity_type="Customer",
            entity_id=customer.id,
            changes={"email": normalized_email, "user_id": str(user.id)},
            actor_user=user,
        )
        tokens = _issue_tokens(user)
        db.session.commit()
        return user, tokens
    except IntegrityError as error:
        db.session.rollback()
        raise ConflictError(
            "The customer profile could not be activated because its email is already in use."
        ) from error
    except Exception:
        db.session.rollback()
        raise


def refresh_access_token(user: User) -> str:
    return create_access_token(
        identity=str(user.id),
        additional_claims={"role": user.role.value, "email": user.email},
    )


def activation_expiry(hours: int = 48) -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=hours)
