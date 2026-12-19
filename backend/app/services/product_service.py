from decimal import Decimal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import PolicyProduct, PolicyProductVersion, User
from app.models.enums import PolicyType, UserRole
from app.services.audit_service import AuditService
from app.utils.errors import ConflictError, ForbiddenError, NotFoundError
from app.utils.pagination import PaginationResult, paginate_query


def _require_admin(actor_user: User) -> None:
    if not actor_user.is_active or actor_user.role is not UserRole.ADMIN:
        raise ForbiddenError("Administrator access is required.")


def _audit_value(value):
    if hasattr(value, "value"):
        return value.value
    if isinstance(value, Decimal):
        return str(value)
    return value


class ProductService:
    @staticmethod
    def create_product(data: dict, actor_user: User) -> PolicyProduct:
        _require_admin(actor_user)
        try:
            code = data["code"].strip().upper()
            if db.session.execute(
                select(PolicyProduct.id).where(PolicyProduct.code == code)
            ).first():
                raise ConflictError("A product with this code already exists.")
            product = PolicyProduct(
                code=code,
                name=data["name"].strip(),
                policy_type=PolicyType(data["policy_type"]),
                description=data.get("description"),
                coverage_amount=data["coverage_amount"],
                base_premium=data["base_premium"],
                duration_days=data["duration_days"],
                is_active=data.get("is_active", True),
            )
            db.session.add(product)
            db.session.flush()
            version = PolicyProductVersion(
                product_id=product.id,
                version_number=1,
                policy_type=product.policy_type,
                coverage_amount=product.coverage_amount,
                base_premium=product.base_premium,
                duration_days=product.duration_days,
                is_current=True,
                created_by_user_id=actor_user.id,
            )
            db.session.add(version)
            AuditService.log(
                action="POLICY_PRODUCT_CREATED",
                entity_type="PolicyProduct",
                entity_id=product.id,
                changes={
                    "code": product.code,
                    "name": product.name,
                    "policy_type": product.policy_type.value,
                    "coverage_amount": str(product.coverage_amount),
                    "base_premium": str(product.base_premium),
                    "duration_days": product.duration_days,
                    "is_active": product.is_active,
                },
                actor_user=actor_user,
            )
            db.session.commit()
            return product
        except IntegrityError as error:
            db.session.rollback()
            raise ConflictError("A product with this code already exists.") from error
        except Exception:
            db.session.rollback()
            raise

    @staticmethod
    def list_products(
        filters: dict, actor_user: User
    ) -> PaginationResult[PolicyProduct]:
        if not actor_user.is_active or actor_user.role not in (
            UserRole.ADMIN,
            UserRole.AGENT,
            UserRole.CUSTOMER,
        ):
            raise ForbiddenError("Authenticated user access is required.")

        statement = select(PolicyProduct)
        if actor_user.role is not UserRole.ADMIN:
            statement = statement.where(PolicyProduct.is_active.is_(True))
        elif filters.get("is_active") is not None:
            statement = statement.where(
                PolicyProduct.is_active.is_(filters["is_active"])
            )
        if filters.get("policy_type"):
            statement = statement.where(
                PolicyProduct.policy_type == PolicyType(filters["policy_type"])
            )
        statement = statement.order_by(
            PolicyProduct.created_at.desc(), PolicyProduct.id
        )
        return paginate_query(statement, filters["page"], filters["per_page"])

    @staticmethod
    def get_product(product_id: UUID, actor_user: User) -> PolicyProduct:
        if not actor_user.is_active or actor_user.role not in (
            UserRole.ADMIN,
            UserRole.AGENT,
            UserRole.CUSTOMER,
        ):
            raise ForbiddenError("Authenticated user access is required.")
        product = db.session.execute(
            select(PolicyProduct).where(PolicyProduct.id == product_id)
        ).scalar_one_or_none()
        if (
            product is None
            or (
                actor_user.role is not UserRole.ADMIN
                and not product.is_active
            )
        ):
            raise NotFoundError("Policy product not found.")
        return product

    @staticmethod
    def list_product_versions(
        product_id: UUID, actor_user: User
    ) -> list[PolicyProductVersion]:
        ProductService.get_product(product_id, actor_user)
        return list(
            db.session.execute(
                select(PolicyProductVersion)
                .where(PolicyProductVersion.product_id == product_id)
                .order_by(PolicyProductVersion.version_number)
            ).scalars()
        )

    @staticmethod
    def update_product(
        product_id: UUID, data: dict, actor_user: User
    ) -> PolicyProduct:
        _require_admin(actor_user)
        try:
            product = db.session.execute(
                select(PolicyProduct)
                .where(PolicyProduct.id == product_id)
                .with_for_update()
            ).scalar_one_or_none()
            if product is None:
                raise NotFoundError("Policy product not found.")

            current_version = db.session.execute(
                select(PolicyProductVersion)
                .where(
                    PolicyProductVersion.product_id == product.id,
                    PolicyProductVersion.is_current.is_(True),
                )
                .with_for_update()
            ).scalar_one_or_none()
            if current_version is None:
                raise ConflictError("The product has no current version.")

            commercial_fields = (
                "policy_type",
                "coverage_amount",
                "base_premium",
                "duration_days",
            )
            commercial_change = any(
                field in data
                and (
                    PolicyType(data[field])
                    if field == "policy_type"
                    else data[field]
                )
                != getattr(current_version, field)
                for field in commercial_fields
            )
            changes = {}
            for field, value in data.items():
                previous = getattr(product, field)
                if field == "policy_type":
                    value = PolicyType(value)
                elif field == "code":
                    value = value.strip().upper()
                elif field == "name":
                    value = value.strip()
                if previous != value:
                    changes[field] = {
                        "before": _audit_value(previous),
                        "after": _audit_value(value),
                    }
                    setattr(product, field, value)

            if commercial_change:
                current_version.is_current = False
                db.session.flush()
                next_version = PolicyProductVersion(
                    product_id=product.id,
                    version_number=current_version.version_number + 1,
                    policy_type=product.policy_type,
                    coverage_amount=product.coverage_amount,
                    base_premium=product.base_premium,
                    duration_days=product.duration_days,
                    is_current=True,
                    created_by_user_id=actor_user.id,
                )
                db.session.add(next_version)
                changes["version_number"] = {
                    "before": current_version.version_number,
                    "after": next_version.version_number,
                }

            if changes:
                db.session.flush()
                AuditService.log(
                    action="POLICY_PRODUCT_UPDATED",
                    entity_type="PolicyProduct",
                    entity_id=product.id,
                    changes=changes,
                    actor_user=actor_user,
                )
            db.session.commit()
            return product
        except IntegrityError as error:
            db.session.rollback()
            raise ConflictError("A product with this code already exists.") from error
        except Exception:
            db.session.rollback()
            raise
