from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy import select, insert, func, desc, cast, Date
from app.models import reading_sessions, books
from app.domain import ReadingSession, BookProgress
from datetime import datetime, date
import uuid as uuid_module


class ReadingRepository:
    def __init__(self, conn: AsyncConnection):
        self.conn = conn

    async def create_session(
        self,
        user_id: uuid_module.UUID,
        book_id: uuid_module.UUID,
        pages_read: int,
        session_date: datetime | None = None,
    ) -> ReadingSession:
        if session_date is None:
            session_date = datetime.utcnow()

        read_on_date = (
            session_date.date() if isinstance(session_date, datetime) else session_date
        )

        stmt = (
            insert(reading_sessions)
            .values(
                user_id=user_id,
                book_id=book_id,
                pages=pages_read,
                read_on=read_on_date,
            )
            .returning(reading_sessions)
        )
        result = await self.conn.execute(stmt)
        row = result.first()
        return ReadingSession.from_db(dict(row._mapping))

    async def get_book_progress(
        self, user_id: uuid_module.UUID, book_id: uuid_module.UUID
    ) -> BookProgress | None:
        stmt = (
            select(
                books.c.id.label("book_id"),
                books.c.title,
                books.c.authors,
                books.c.page_count.label("total_pages"),
                func.sum(reading_sessions.c.pages).label("pages_read"),
                func.max(reading_sessions.c.read_on).label("last_read_date"),
            )
            .select_from(
                reading_sessions.join(books, reading_sessions.c.book_id == books.c.id)
            )
            .where(reading_sessions.c.user_id == user_id)
            .where(reading_sessions.c.book_id == book_id)
            .group_by(books.c.id, books.c.title, books.c.authors, books.c.page_count)
        )

        result = await self.conn.execute(stmt)
        row = result.first()

        if not row:
            return None

        data = dict(row._mapping)
        pages_read = data["pages_read"] or 0
        total_pages = data["total_pages"] or 1
        data["progress_percentage"] = round((pages_read / total_pages) * 100, 2)

        return BookProgress.from_db(data)

    async def get_all_progress(self, user_id: uuid_module.UUID) -> list[BookProgress]:
        stmt = (
            select(
                books.c.id.label("book_id"),
                books.c.title,
                books.c.authors,
                books.c.page_count.label("total_pages"),
                func.sum(reading_sessions.c.pages).label("pages_read"),
                func.max(reading_sessions.c.read_on).label("last_read_date"),
            )
            .select_from(
                reading_sessions.join(books, reading_sessions.c.book_id == books.c.id)
            )
            .where(reading_sessions.c.user_id == user_id)
            .group_by(books.c.id, books.c.title, books.c.authors, books.c.page_count)
            .order_by(desc("last_read_date"))
        )

        result = await self.conn.execute(stmt)
        progress_list = []

        for row in result:
            data = dict(row._mapping)
            pages_read = data["pages_read"] or 0
            total_pages = data["total_pages"] or 1
            data["progress_percentage"] = round((pages_read / total_pages) * 100, 2)
            progress_list.append(BookProgress.from_db(data))

        return progress_list

    async def get_monthly_summary(
        self, user_id: uuid_module.UUID, year: int, month: int
    ) -> dict:
        start_date = date(year, month, 1)
        if month == 12:
            end_date = date(year + 1, 1, 1)
        else:
            end_date = date(year, month + 1, 1)

        stmt = (
            select(
                func.sum(reading_sessions.c.pages).label("total_pages"),
                func.count(func.distinct(reading_sessions.c.book_id)).label(
                    "unique_books"
                ),
                func.count(reading_sessions.c.id).label("reading_sessions"),
            )
            .where(reading_sessions.c.user_id == user_id)
            .where(reading_sessions.c.read_on >= start_date)
            .where(reading_sessions.c.read_on < end_date)
        )

        result = await self.conn.execute(stmt)
        row = result.first()

        return {
            "total_pages": row.total_pages or 0,
            "unique_books": row.unique_books or 0,
            "reading_sessions": row.reading_sessions or 0,
            "month": month,
            "year": year,
        }

    async def get_recent_sessions(
        self, user_id: uuid_module.UUID, limit: int = 10
    ) -> list[ReadingSession]:
        stmt = (
            select(reading_sessions)
            .where(reading_sessions.c.user_id == user_id)
            .order_by(desc(reading_sessions.c.read_on))
            .limit(limit)
        )

        result = await self.conn.execute(stmt)
        return [ReadingSession.from_db(dict(row._mapping)) for row in result]
