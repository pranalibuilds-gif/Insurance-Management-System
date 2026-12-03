from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Customer, User
from app.models.enums import UserRole
from app.services.audit_service import AuditService
from app.services.identity_service import lock_email
from app.utils.errors import ConflictError, ForbiddenError, NotFoundError
from app.utils.security import hash_password, normalize_email


def _require_admin(actor: User) -> None:
    if not actor.is_active or actor.role is not UserRole.ADMIN:
        raise ForbiddenError("Administrator access is required.")


class UserService:
    @staticmethod
    def create_staff_user(data: dict, actor: User) -> User:
        _require_admin(actor)
        email = normalize_email(data["email"])
        role = UserRole(data["role"])
        if role not in (UserRole.ADMIN, UserRole.AGENT):
            raise ForbiddenError("Only ADMIN and AGENT accounts may be created here.")

        try:
            lock_email(email)
            user_exists = db.session.execute(
                select(User.id).where(User.email == email)
            ).first()
            customer_exists = db.session.execute(
                select(Customer.id).where(Customer.email == email)
            ).first()
            if user_exists or customer_exists:
                raise ConflictError("This email is already in use.")

            user = User(
                name=data["name"].strip(),
                email=email,
                password_hash=hash_password(data["password"]),
                role=role,
            )
            db.session.add(user)
            db.session.flush()
            AuditService.log(
                action="STAFF_USER_CREATED",
                entity_type="User",
                entity_id=user.id,
                changes={"email": email, "role": role.value},
                actor_user=actor,
            )
            db.session.commit()
            return user
        except IntegrityError as error:
            db.session.rollback()
            raise ConflictError("This email is already in use.") from error
        except Exception:
            db.session.rollback()
            raise

    @staticmethod
    def list_users(
        actor: User, page: int = 1, per_page: int = 20, role: str | None = None
    ) -> tuple[list[User], dict[str, int]]:
        _require_admin(actor)
        if page < 1:
            raise ValueError("page must be a positive integer")
        if not 1 <= per_page <= 100:
            raise ValueError("per_page must be between 1 and 100")

        statement = select(User)
        count_statement = select(func.count()).select_from(User)
        if role is not None:
            try:
                normalized_role = UserRole(role)
            except ValueError as error:
                raise ValueError("role must be ADMIN, AGENT, or CUSTOMER") from error
            statement = statement.where(User.role == normalized_role)
            count_statement = count_statement.where(User.role == normalized_role)

        total = db.session.execute(count_statement).scalar_one()
        users = db.session.execute(
            statement.order_by(User.created_at.desc(), User.id)
            .offset((page - 1) * per_page)
            .limit(per_page)
        ).scalars().all()
        return users, {
            "page": page,
            "per_page": per_page,
            "total": total,
            "pages": (total + per_page - 1) // per_page,
        }

    @staticmethod
    def set_active(user_id: UUID, is_active: bool, actor: User) -> User:
        _require_admin(actor)
        if not is_active and user_id == actor.id:
            raise ConflictError("Administrators cannot deactivate their own account.")

        try:
            user = db.session.execute(
                select(User).where(User.id == user_id).with_for_update()
            ).scalar_one_or_none()
            if user is None:
                raise NotFoundError("User not found.")
            previous = user.is_active
            user.is_active = is_active
            db.session.flush()
            AuditService.log(
                action="USER_STATUS_CHANGED",
                entity_type="User",
                entity_id=user.id,
                changes={
                    "is_active": {"before": previous, "after": user.is_active}
                },
                actor_user=actor,
            )
            db.session.commit()
            return user
        except Exception:
            db.session.rollback()
            raise
