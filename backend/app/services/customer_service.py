from datetime import date, datetime
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Customer, User
from app.models.enums import KycStatus, UserRole
from app.services.audit_service import AuditService
from app.services.auth_service import activation_expiry
from app.services.identity_service import lock_email
from app.utils.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
)
from app.utils.pagination import PaginationResult, paginate_query
from app.utils.security import (
    generate_activation_token,
    hash_activation_token,
    normalize_email,
)


def _require_staff(actor_user: User) -> None:
    if not actor_user.is_active or actor_user.role not in (
        UserRole.ADMIN,
        UserRole.AGENT,
    ):
        raise ForbiddenError("Administrator or agent access is required.")


def _get_accessible_customer(
    customer_id: UUID, actor_user: User, lock: bool = False
) -> Customer:
    statement = select(Customer).where(Customer.id == customer_id)
    if lock:
        statement = statement.with_for_update()
    customer = db.session.execute(statement).scalar_one_or_none()
    if customer is None:
        raise NotFoundError("Customer not found.")
    if (
        actor_user.role is UserRole.AGENT
        and customer.assigned_agent_id != actor_user.id
    ):
        raise NotFoundError("Customer not found.")
    return customer


def _resolve_active_agent(agent_id: UUID | None) -> User | None:
    if agent_id is None:
        return None
    agent = db.session.execute(
        select(User).where(User.id == agent_id)
    ).scalar_one_or_none()
    if (
        agent is None
        or not agent.is_active
        or agent.role is not UserRole.AGENT
    ):
        raise NotFoundError("The assigned user is not an active agent.")
    return agent


def _audit_value(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if hasattr(value, "value"):
        return value.value
    if isinstance(value, UUID):
        return str(value)
    return value


class CustomerService:
    @staticmethod
    def create_customer(
        data: dict, actor_user: User
    ) -> tuple[Customer, str]:
        _require_staff(actor_user)
        email = normalize_email(data["email"])
        requested_agent_id = data.get("assigned_agent_id")
        if actor_user.role is UserRole.AGENT:
            if requested_agent_id not in (None, actor_user.id):
                raise ForbiddenError("Agents may only assign customers to themselves.")
            assigned_agent_id = actor_user.id
        else:
            assigned_agent_id = requested_agent_id

        try:
            lock_email(email)
            if db.session.execute(
                select(User.id).where(User.email == email)
            ).first() or db.session.execute(
                select(Customer.id).where(Customer.email == email)
            ).first():
                raise ConflictError("This email is already in use.")
            _resolve_active_agent(assigned_agent_id)

            activation_code = generate_activation_token()
            customer = Customer(
                name=data["name"].strip(),
                email=email,
                dob=data.get("dob"),
                phone=data.get("phone"),
                address=data.get("address"),
                assigned_agent_id=assigned_agent_id,
                activation_code_hash=hash_activation_token(activation_code),
                activation_expires_at=activation_expiry(),
            )
            db.session.add(customer)
            db.session.flush()
            AuditService.log(
                action="CUSTOMER_CREATED",
                entity_type="Customer",
                entity_id=customer.id,
                changes={
                    "email": email,
                    "assigned_agent_id": _audit_value(assigned_agent_id),
                    "kyc_status": customer.kyc_status.value,
                },
                actor_user=actor_user,
            )
            db.session.commit()
            return customer, activation_code
        except IntegrityError as error:
            db.session.rollback()
            raise ConflictError("This email or assigned agent is no longer available.") from error
        except Exception:
            db.session.rollback()
            raise

    @staticmethod
    def regenerate_activation_code(
        customer_id: UUID, actor_user: User
    ) -> tuple[Customer, str]:
        _require_staff(actor_user)
        try:
            email = db.session.execute(
                select(Customer.email).where(Customer.id == customer_id)
            ).scalar_one_or_none()
            if email is None:
                raise NotFoundError("Customer not found.")
            lock_email(email)
            customer = _get_accessible_customer(customer_id, actor_user, lock=True)
            if customer.user_id is not None:
                raise ConflictError("This customer account has already been activated.")

            activation_code = generate_activation_token()
            customer.activation_code_hash = hash_activation_token(activation_code)
            customer.activation_expires_at = activation_expiry()
            AuditService.log(
                action="CUSTOMER_ACTIVATION_CODE_REGENERATED",
                entity_type="Customer",
                entity_id=customer.id,
                changes={
                    "email": customer.email,
                    "activation_code_rotated": True,
                },
                actor_user=actor_user,
            )
            db.session.commit()
            return customer, activation_code
        except Exception:
            db.session.rollback()
            raise

    @staticmethod
    def list_customers(
        filters: dict, actor_user: User
    ) -> PaginationResult[Customer]:
        _require_staff(actor_user)
        statement = select(Customer)
        if actor_user.role is UserRole.AGENT:
            statement = statement.where(
                Customer.assigned_agent_id == actor_user.id
            )
        if filters.get("search"):
            pattern = f"%{filters['search']}%"
            statement = statement.where(
                or_(
                    Customer.name.ilike(pattern),
                    Customer.email.ilike(pattern),
                    Customer.phone.ilike(pattern),
                )
            )
        if filters.get("kyc_status"):
            statement = statement.where(
                Customer.kyc_status == KycStatus(filters["kyc_status"])
            )
        if filters.get("assigned_agent_id") is not None:
            statement = statement.where(
                Customer.assigned_agent_id == filters["assigned_agent_id"]
            )
        statement = statement.order_by(Customer.created_at.desc(), Customer.id)
        return paginate_query(statement, filters["page"], filters["per_page"])

    @staticmethod
    def get_customer(customer_id: UUID, actor_user: User) -> Customer:
        _require_staff(actor_user)
        return _get_accessible_customer(customer_id, actor_user)

    @staticmethod
    def update_customer(
        customer_id: UUID, data: dict, actor_user: User
    ) -> Customer:
        _require_staff(actor_user)
        try:
            customer = _get_accessible_customer(customer_id, actor_user)
            if (
                "assigned_agent_id" in data
                and actor_user.role is not UserRole.ADMIN
                and data["assigned_agent_id"] != actor_user.id
            ):
                raise ForbiddenError("Only administrators may reassign customers.")
            if "assigned_agent_id" in data:
                _resolve_active_agent(data["assigned_agent_id"])

            changes = {}
            for field, value in data.items():
                previous = getattr(customer, field)
                if field == "kyc_status":
                    value = KycStatus(value)
                if previous != value:
                    changes[field] = {
                        "before": _audit_value(previous),
                        "after": _audit_value(value),
                    }
                    setattr(customer, field, value)

            if changes:
                db.session.flush()
                AuditService.log(
                    action="CUSTOMER_UPDATED",
                    entity_type="Customer",
                    entity_id=customer.id,
                    changes=changes,
                    actor_user=actor_user,
                )
            db.session.commit()
            return customer
        except IntegrityError as error:
            db.session.rollback()
            raise ConflictError("The customer update conflicts with current data.") from error
        except Exception:
            db.session.rollback()
            raise

    @staticmethod
    def get_my_customer_profile(actor_user: User) -> Customer:
        if not actor_user.is_active or actor_user.role is not UserRole.CUSTOMER:
            raise ForbiddenError("Customer access is required.")
        customer = db.session.execute(
            select(Customer).where(Customer.user_id == actor_user.id)
        ).scalar_one_or_none()
        if customer is None:
            raise NotFoundError("Customer profile not found.")
        return customer
