from dataclasses import dataclass
from typing import Generic, TypeVar

from sqlalchemy import func, select
from sqlalchemy.sql import Select

from app.extensions import db

T = TypeVar("T")


@dataclass(frozen=True)
class PaginationResult(Generic[T]):
    items: list[T]
    total: int
    page: int
    per_page: int
    pages: int

    def as_dict(self) -> dict:
        return {
            "items": self.items,
            "total": self.total,
            "page": self.page,
            "per_page": self.per_page,
            "pages": self.pages,
        }


def paginate_query(
    statement: Select, page: int, per_page: int
) -> PaginationResult:
    page = max(1, int(page))
    per_page = min(100, max(1, int(per_page)))
    count_statement = select(func.count()).select_from(
        statement.order_by(None).subquery()
    )
    total = db.session.execute(count_statement).scalar_one()
    items = db.session.execute(
        statement.offset((page - 1) * per_page).limit(per_page)
    ).scalars().all()
    return PaginationResult(
        items=items,
        total=total,
        page=page,
        per_page=per_page,
        pages=(total + per_page - 1) // per_page,
    )
