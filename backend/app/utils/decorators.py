from functools import wraps
from typing import Callable, TypeVar
from uuid import UUID

from flask_jwt_extended import get_jwt_identity, verify_jwt_in_request
from sqlalchemy import select

from app.extensions import db
from app.models import User
from app.models.enums import UserRole
from app.utils.errors import ForbiddenError, UnauthorizedError

ViewFunction = TypeVar("ViewFunction", bound=Callable)


def get_current_user() -> User:
    identity = get_jwt_identity()
    try:
        user_id = UUID(str(identity))
    except (ValueError, TypeError, AttributeError) as error:
        raise UnauthorizedError("The access token is invalid.") from error

    user = db.session.execute(
        select(User).where(User.id == user_id)
    ).scalar_one_or_none()
    if user is None:
        raise UnauthorizedError("The access token is invalid.")
    if not user.is_active:
        raise ForbiddenError("This account is inactive.")
    return user


def role_required(*allowed_roles: UserRole | str):
    roles = {
        role.value if isinstance(role, UserRole) else str(role)
        for role in allowed_roles
    }

    def decorator(view: ViewFunction) -> ViewFunction:
        @wraps(view)
        def wrapped(*args, **kwargs):
            verify_jwt_in_request()
            user = get_current_user()
            if user.role.value not in roles:
                raise ForbiddenError("You do not have permission to access this resource.")
            return view(*args, **kwargs)

        return wrapped  # type: ignore[return-value]

    return decorator
