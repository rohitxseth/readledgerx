"""Reading Service - Reading session operations.

All reading data operations. Reading sessions are append-only events.
"""
import uuid
import logging
from datetime import date, datetime
from typing import Optional, List, Dict
from sqlalchemy import select, func, and_, extract
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.models import ReadingSession, Book, User

logger = logging.getLogger(__name__)


async def add_reading(
    db: AsyncSession,
    user_id: uuid.UUID,
    book_id: uuid.UUID,
    pages: int,
    read_on: date
) -> ReadingSession:
    """Add a new reading session (append-only).
    
    Args:
        db: Database session
        user_id: User's UUID
        book_id: Book's UUID
        pages: Number of pages read
        read_on: Date of reading
    
    Returns:
        Created ReadingSession
    """
    logger.info(f"Adding reading session: user={user_id}, book={book_id}, pages={pages}, date={read_on}")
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
    logger.info(f"Reading session created successfully: {session.id}")
    return session


async def get_book_progress(
    db: AsyncSession,
    user_id: uuid.UUID,
    book_id: uuid.UUID
) -> dict:
    """Get total reading progress for a book.
    
    Returns:
        Dict with pages_read, total_pages, progress_percent
    """
    logger.info(f"Getting book progress: user={user_id}, book={book_id}")
    # Get total pages read
    stmt = select(func.sum(ReadingSession.pages)).where(
        and_(
            ReadingSession.user_id == user_id,
            ReadingSession.book_id == book_id
        )
    )
    result = await db.execute(stmt)
    pages_read = result.scalar() or 0
    
    # Get book info for total pages
    book_stmt = select(Book).where(Book.id == book_id)
    book_result = await db.execute(book_stmt)
    book = book_result.scalar_one_or_none()
    
    if not book:
        logger.warning(f"Book not found: {book_id}")
    
    total_pages = book.page_count if book and book.page_count else None
    progress_percent = None
    
    if total_pages and total_pages > 0:
        progress_percent = min(100, round((pages_read / total_pages) * 100))
    elif pages_read > 0 and not total_pages:
        logger.warning(f"Book {book_id} has no page count, cannot calculate percentage")
    
    logger.info(f"Book progress: {pages_read} pages read, {progress_percent}% complete")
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
    """Get reading summary for a month.
    
    Args:
        db: Database session
        user_id: User's UUID
        month: Month number (1-12), defaults to current month
        year: Year, defaults to current year
    
    Returns:
        Dict with month, books read, total pages, per-book breakdown
    """
    today = date.today()
    target_month = month or today.month
    target_year = year or today.year
    
    logger.info(f"Getting monthly summary: user={user_id}, month={target_month}, year={target_year}")
    
    # Get all sessions for the month
    stmt = select(ReadingSession).where(
        and_(
            ReadingSession.user_id == user_id,
            extract('month', ReadingSession.read_on) == target_month,
            extract('year', ReadingSession.read_on) == target_year
        )
    ).options(selectinload(ReadingSession.book))
    
    result = await db.execute(stmt)
    sessions = result.scalars().all()
    
    logger.info(f"Found {len(sessions)} reading sessions for {target_month}/{target_year}")
    
    # Aggregate by book
    book_totals: dict = {}
    for session in sessions:
        book = session.book
        if book.id not in book_totals:
            book_totals[book.id] = {
                "book": book,
                "pages": 0
            }
        book_totals[book.id]["pages"] += session.pages
    
    total_pages = sum(b["pages"] for b in book_totals.values())
    
    logger.info(f"Monthly summary: {len(book_totals)} books, {total_pages} total pages")
    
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
    """Get recent reading sessions.
    
    Args:
        db: Database session
        user_id: User's UUID
        limit: Max number of sessions
    
    Returns:
        List of reading session dicts with book info
    """
    logger.info(f"Getting recent reads: user={user_id}, limit={limit}")
    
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
    
    logger.info(f"Retrieved {len(sessions)} recent reading sessions")
    
    return [
        {
            "session_id": str(session.id),
            "book": session.book,
            "pages": session.pages,
            "read_on": session.read_on.isoformat()
        }
        for session in sessions
    ]


async def ensure_user_exists(db: AsyncSession, user_id: uuid.UUID) -> User:
    """Ensure user exists, create if not.
    
    This is a helper for the demo. In production, users would be
    created via proper registration.
    """
    logger.info(f"Ensuring user exists: {user_id}")
    stmt = select(User).where(User.id == user_id)
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()
    
    if not user:
        logger.info(f"User {user_id} not found, creating new user")
        user = User(id=user_id)
        db.add(user)
        await db.commit()
        await db.refresh(user)
    else:
        logger.info(f"User {user_id} already exists")
    
    return user
