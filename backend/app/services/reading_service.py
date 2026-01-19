import uuid
import logging
from datetime import date
from typing import Optional, List, Dict
from sqlalchemy import select, insert, func, and_, extract
from sqlalchemy.ext.asyncio import AsyncConnection
from app.models import reading_sessions, books

logger = logging.getLogger(__name__)


async def add_reading(
    conn: AsyncConnection,
    user_id: uuid.UUID,
    book_id: uuid.UUID,
    pages: int,
    read_on: date,
) -> dict:
    """
    Insert a reading session event (append-only).
    Returns the created session as dict.
    """
    stmt = (
        insert(reading_sessions)
        .values(user_id=user_id, book_id=book_id, pages=pages, read_on=read_on)
        .returning(reading_sessions)
    )
    result = await conn.execute(stmt)
    session_row = result.first()
    return dict(session_row._mapping)


async def get_book_progress(
    conn: AsyncConnection, user_id: uuid.UUID, book_id: uuid.UUID
) -> dict:
    """
    Compute aggregate progress for a user on a specific book.
    Returns: book metadata, pages_read (sum), total_pages, progress_percent.
    Ownership enforced via user_id filter.
    """
    # Sum pages read by this user for this book
    pages_stmt = select(func.sum(reading_sessions.c.pages)).where(
        and_(
            reading_sessions.c.user_id == user_id, reading_sessions.c.book_id == book_id
        )
    )
    pages_result = await conn.execute(pages_stmt)
    pages_read = pages_result.scalar() or 0

    # Fetch book metadata
    book_stmt = select(books).where(books.c.id == book_id)
    book_result = await conn.execute(book_stmt)
    book_row = book_result.first()

    if not book_row:
        return {
            "book": None,
            "pages_read": pages_read,
            "total_pages": None,
            "progress_percent": None,
        }

    book_dict = dict(book_row._mapping)
    total_pages = book_dict.get("page_count")
    progress_percent = None

    if total_pages and total_pages > 0:
        progress_percent = min(100, round((pages_read / total_pages) * 100))

    return {
        "book": book_dict,
        "pages_read": pages_read,
        "total_pages": total_pages,
        "progress_percent": progress_percent,
    }


async def get_monthly_summary(
    conn: AsyncConnection,
    user_id: uuid.UUID,
    month: Optional[int] = None,
    year: Optional[int] = None,
) -> dict:
    """
    Aggregate reading stats for a given month.
    Returns: month, year, books_read (distinct count), total_pages, books list.
    Ownership enforced via user_id filter.
    """
    today = date.today()
    target_month = month or today.month
    target_year = year or today.year

    # Join reading_sessions with books to fetch metadata + pages
    stmt = (
        select(
            reading_sessions.c.book_id,
            books.c.id,
            books.c.title,
            books.c.authors,
            books.c.thumbnail_url,
            books.c.page_count,
            func.sum(reading_sessions.c.pages).label("pages_read"),
        )
        .select_from(
            reading_sessions.join(books, reading_sessions.c.book_id == books.c.id)
        )
        .where(
            and_(
                reading_sessions.c.user_id == user_id,
                extract("month", reading_sessions.c.read_on) == target_month,
                extract("year", reading_sessions.c.read_on) == target_year,
            )
        )
        .group_by(
            reading_sessions.c.book_id,
            books.c.id,
            books.c.title,
            books.c.authors,
            books.c.thumbnail_url,
            books.c.page_count,
        )
    )

    result = await conn.execute(stmt)
    rows = result.all()

    books_list = []
    total_pages = 0

    for row in rows:
        book_data = {
            "id": str(row.id),
            "title": row.title,
            "authors": row.authors,
            "thumbnail_url": row.thumbnail_url,
            "page_count": row.page_count,
        }
        pages_read = row.pages_read or 0
        books_list.append({"book": book_data, "pages": pages_read})
        total_pages += pages_read

    return {
        "month": target_month,
        "year": target_year,
        "books_read": len(books_list),
        "total_pages": total_pages,
        "books": books_list,
    }


async def get_recent_reads(
    conn: AsyncConnection, user_id: uuid.UUID, limit: int = 10
) -> List[Dict]:
    """
    Fetch recent reading sessions with book metadata.
    Ownership enforced via user_id filter.
    """
    stmt = (
        select(
            reading_sessions.c.id,
            reading_sessions.c.pages,
            reading_sessions.c.read_on,
            books.c.id.label("book_id"),
            books.c.title,
            books.c.authors,
            books.c.thumbnail_url,
            books.c.page_count,
        )
        .select_from(
            reading_sessions.join(books, reading_sessions.c.book_id == books.c.id)
        )
        .where(reading_sessions.c.user_id == user_id)
        .order_by(
            reading_sessions.c.read_on.desc(), reading_sessions.c.created_at.desc()
        )
        .limit(limit)
    )

    result = await conn.execute(stmt)
    rows = result.all()

    sessions = []
    for row in rows:
        book_data = {
            "id": str(row.book_id),
            "title": row.title,
            "authors": row.authors,
            "thumbnail_url": row.thumbnail_url,
            "page_count": row.page_count,
        }
        sessions.append(
            {
                "session_id": str(row.id),
                "book": book_data,
                "pages": row.pages,
                "read_on": row.read_on.isoformat(),
            }
        )

    return sessions
