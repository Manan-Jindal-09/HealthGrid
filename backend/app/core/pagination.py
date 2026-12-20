"""Page-number pagination shared by every list endpoint.

GET /api/hospitals?page=2&page_size=20
-> {"items": [...], "total": 57, "page": 2, "page_size": 20, "pages": 3}
"""

from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Query
from pydantic import BaseModel
from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

MAX_PAGE_SIZE = 100


@dataclass(frozen=True)
class PageParams:
    page: int
    page_size: int

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def _page_params(
    page: Annotated[int, Query(ge=1, le=10_000, description="1-based page number.")] = 1,
    page_size: Annotated[
        int, Query(ge=1, le=MAX_PAGE_SIZE, description="Items per page (max 100).")
    ] = 20,
) -> PageParams:
    return PageParams(page=page, page_size=page_size)


Pagination = Annotated[PageParams, Depends(_page_params)]


class Page[ItemT](BaseModel):
    items: list[ItemT]
    total: int
    page: int
    page_size: int
    pages: int


def count_rows(db: Session, statement: Select[Any]) -> int:
    """Total number of rows a (filtered, unordered) SELECT returns."""
    return db.scalar(select(func.count()).select_from(statement.order_by(None).subquery())) or 0


def build_page[ItemT](items: list[ItemT], total: int, params: PageParams) -> Page[ItemT]:
    pages = (total + params.page_size - 1) // params.page_size if total else 0
    return Page[ItemT](
        items=items, total=total, page=params.page, page_size=params.page_size, pages=pages
    )
