from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select, update

from app.extensions import db
from app.models import Notification, User
from app.utils.errors import NotFoundError
from app.utils.pagination import PaginationResult, paginate_query


class NotificationService:
    @staticmethod
    def notify(
        user_id: UUID | None,
        event_type: str,
        title: str,
        message: str,
        entity_type: str | None = None,
        entity_id: UUID | None = None,
    ) -> None:
        if user_id is None:
            return
        db.session.add(
            Notification(
                user_id=user_id,
                event_type=event_type,
                title=title,
                message=message,
                entity_type=entity_type,
                entity_id=entity_id,
            )
        )

    @staticmethod
    def list_notifications(
        user: User,
        is_read: bool | None = None,
        page: int = 1,
        per_page: int = 20,
    ) -> tuple[PaginationResult[Notification], int]:
        statement = select(Notification).where(
            Notification.user_id == user.id
        )
        if is_read is not None:
            statement = statement.where(Notification.is_read.is_(is_read))
        statement = statement.order_by(
            Notification.created_at.desc(), Notification.id.desc()
        )
        result = paginate_query(statement, page, per_page)
        unread_count = db.session.execute(
            select(func.count(Notification.id)).where(
                Notification.user_id == user.id,
                Notification.is_read.is_(False),
            )
        ).scalar_one()
        return result, unread_count

    @staticmethod
    def mark_read(notification_id: UUID, user: User) -> Notification:
        notification = db.session.execute(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.user_id == user.id,
            )
        ).scalar_one_or_none()
        if notification is None:
            raise NotFoundError("Notification not found.")
        if not notification.is_read:
            notification.is_read = True
            notification.read_at = datetime.now(UTC)
            try:
                db.session.commit()
            except Exception:
                db.session.rollback()
                raise
        return notification

    @staticmethod
    def mark_all_read(user: User) -> int:
        now = datetime.now(UTC)
        try:
            result = db.session.execute(
                update(Notification)
                .where(
                    Notification.user_id == user.id,
                    Notification.is_read.is_(False),
                )
                .values(is_read=True, read_at=now)
                .execution_options(synchronize_session=False)
            )
            updated_count = result.rowcount or 0
            db.session.commit()
            return updated_count
        except Exception:
            db.session.rollback()
            raise
