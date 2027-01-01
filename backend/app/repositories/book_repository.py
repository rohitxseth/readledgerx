import re
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncConnection

from app.domain.mappers import BookMapper
from app.models import books, reading_sessions
from app.schemas.models import Book

_MAX_EDITIONS = 20
_YEAR = re.compile(r"1\d{3}|20\d{2}")


class BookRepository:
    def __init__(self, conn: AsyncConnection):
        self.conn = conn

    async def get_by_id(self, book_id: UUID) -> Book | None:
        stmt = select(books).where(books.c.id == book_id)
        row = (await self.conn.execute(stmt)).first()
        return BookMapper.from_db(dict(row._mapping)) if row else None

    async def get_by_title(self, title: str) -> list[Book]:
        starts_with = func.lower(books.c.title).startswith(
            title.lower().strip(), autoescape=True
        )
        stmt = (
            select(books)
            .where(starts_with)
            .order_by(func.length(books.c.title), books.c.created_at)
            .limit(_MAX_EDITIONS)
        )
        rows = await self.conn.execute(stmt)
        return [BookMapper.from_db(dict(row._mapping)) for row in rows]

    async def get_tracked(self, user_id: UUID) -> list[Book]:
        stmt = (
            select(books)
            .join(reading_sessions, reading_sessions.c.book_id == books.c.id)
            .where(reading_sessions.c.user_id == user_id)
            .group_by(books.c.id)
            .order_by(func.max(reading_sessions.c.created_at).desc())
        )
        rows = await self.conn.execute(stmt)
        return [BookMapper.from_db(dict(row._mapping)) for row in rows]

    async def get_by_google_volume_id(self, google_volume_id: str) -> Book | None:
        stmt = select(books).where(books.c.google_volume_id == google_volume_id)
        row = (await self.conn.execute(stmt)).first()
        return BookMapper.from_db(dict(row._mapping)) if row else None

    async def save(self, book: Book) -> Book:
        # Google Books dates are "YYYY", "YYYY-MM" or "YYYY-MM-DD"; the table
        # stores only the year.
        year = (book.published_date or "").partition("-")[0]
        new = insert(books).values(
            id=book.id,
            google_volume_id=book.google_books_id,
            title=book.title,
            subtitle=book.subtitle,
            authors=book.authors,
            published_year=int(year) if _YEAR.fullmatch(year) else None,
            description=book.description,
            page_count=book.page_count,
            categories=book.categories,
            thumbnail_url=book.thumbnail_url,
        )
        cover = func.coalesce(books.c.thumbnail_url, new.excluded.thumbnail_url)
        stmt = new.on_conflict_do_update(
            index_elements=[books.c.google_volume_id], set_={"thumbnail_url": cover}
        ).returning(books)
        row = (await self.conn.execute(stmt)).one()
        return BookMapper.from_db(dict(row._mapping))
