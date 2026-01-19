import uuid
import logging
from datetime import date
from typing import Optional, List, Dict
from sqlalchemy import select, func, and_, extract
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.models import ReadingSession, Book

logger = logging.getLogger(__name__)


async def add_reading(
    db: AsyncSession,
    user_id: uuid.UUID,
    book_id: uuid.UUID,
    pages: int,
    read_on: date
) -> ReadingSession:
    session = ReadingSession(
        id=uuid.uuid4(),
        user_id=user_id,
        book_id=book_id,
        pages=pages,
        read_on=read_on
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


async def get_book_progress(
    db: AsyncSession,
    user_id: uuid.UUID,
    book_id: uuid.UUID
) -> dict:
    stmt = select(func.sum(ReadingSession.pages)).where(
        and_(
            ReadingSession.user_id == user_id,
            ReadingSession.book_id == book_id
        )
    )
    result = await db.execute(stmt)
    pages_read = result.scalar() or 0
    
    book_stmt = select(Book).where(Book.id == book_id)
    book_result = await db.execute(book_stmt)
    book = book_result.scalar_one_or_none()
    
    total_pages = book.page_count if book and book.page_count else None
    progress_percent = None
    
    if total_pages and total_pages > 0:
        progress_percent = min(100, round((pages_read / total_pages) * 100))
    
    return {
        "book": book,
        "pages_read": pages_read,
        "total_pages": total_pages,
        "progress_percent": progress_percent
    }


async def get_monthly_summary(
    db: AsyncSession,
    user_id: uuid.UUID,
    month: Optional[int] = None,
    year: Optional[int] = None
) -> dict:
    today = date.today()
    target_month = month or today.month
    target_year = year or today.year
    
    stmt = select(ReadingSession).where(
        and_(
            ReadingSession.user_id == user_id,
            extract('month', ReadingSession.read_on) == target_month,
            extract('year', ReadingSession.read_on) == target_year
        )
    ).options(selectinload(ReadingSession.book))
    
    result = await db.execute(stmt)
    sessions = result.scalars().all()
    
    book_totals: dict = {}
    for session in sessions:
        book = session.book
        if book.id not in book_totals:
            book_totals[book.id] = {"book": book, "pages": 0}
        book_totals[book.id]["pages"] += session.pages
    
    total_pages = sum(b["pages"] for b in book_totals.values())
    
    return {
        "month": target_month,
        "year": target_year,
        "books_read": len(book_totals),
        "total_pages": total_pages,
        "books": list(book_totals.values())
    }


async def get_recent_reads(
    db: AsyncSession,
    user_id: uuid.UUID,
    limit: int = 10
) -> List[Dict]:
    stmt = select(ReadingSession).where(
        ReadingSession.user_id == user_id
    ).options(
        selectinload(ReadingSession.book)
    ).order_by(
        ReadingSession.read_on.desc(),
        ReadingSession.created_at.desc()
    ).limit(limit)
    
    result = await db.execute(stmt)
    sessions = result.scalars().all()
    
    return [
        {
            "session_id": str(session.id),
            "book": session.book,
            "pages": session.pages,
            "read_on": session.read_on.isoformat()
        }
        for session in sessions
    ]
