"""Book Service - Book resolution and caching.

Handles book lookup from database and Google Books API.
Implements strict resolution rules:
1. Search database first (case-insensitive)
2. If not found, call Google Books API (maxResults=1)
3. Cache result in database
4. Never call Google Books twice for same title
"""
import uuid
import logging
import httpx
from typing import Optional
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Book

logger = logging.getLogger(__name__)

GOOGLE_BOOKS_API_URL = "https://www.googleapis.com/books/v1/volumes"


async def resolve_book(
    db: AsyncSession,
    book_title: str
) -> Book:
    """Resolve a book by title, fetching from Google Books if needed.
    
    Args:
        db: Database session
        book_title: Title to search for
    
    Returns:
        Book model instance
    
    Raises:
        ValueError: If book cannot be found or created
    """
    logger.info(f"Resolving book: {book_title}")
    # Step 1: Search database (case-insensitive)
    stmt = select(Book).where(func.lower(Book.title) == book_title.lower())
    result = await db.execute(stmt)
    book = result.scalar_one_or_none()
    
    if book:
        logger.info(f"Book found in database: {book.title} (ID: {book.id})")
        return book
    
    logger.info(f"Book not found in database, fetching from Google Books API")
    # Step 2: Call Google Books API
    book_data = await fetch_from_google_books(book_title)
    
    if book_data:
        # Create and store book in database
        book = Book(
            id=uuid.uuid4(),
            google_volume_id=book_data.get("google_volume_id"),
            title=book_data.get("title", book_title),
            authors=book_data.get("authors"),
            page_count=book_data.get("page_count"),
            thumbnail_url=book_data.get("thumbnail_url")
        )
        db.add(book)
        await db.commit()
        await db.refresh(book)
        logger.info(f"Book created from Google Books API: {book.title} (ID: {book.id})")
        return book
    
    # Step 3: Create book with just the title (Google Books failed)
    # This allows logging reading even if Google Books is unavailable
    logger.warning(f"Google Books API failed for '{book_title}', creating book with title only")
    book = Book(
        id=uuid.uuid4(),
        title=book_title
    )
    db.add(book)
    await db.commit()
    await db.refresh(book)
    logger.info(f"Book created with title only: {book.title} (ID: {book.id})")
    return book


async def fetch_from_google_books(title: str) -> Optional[dict]:
    """Fetch book metadata from Google Books API.
    
    Args:
        title: Book title to search for
    
    Returns:
        Dict with book metadata or None if not found
    """
    params = {
        "q": f"intitle:{title}",
        "maxResults": 1
    }
    
    try:
        logger.info(f"Fetching book from Google Books API: {title}")
        async with httpx.AsyncClient() as client:
            response = await client.get(
                GOOGLE_BOOKS_API_URL, params=params, timeout=10.0
            )
            
            if response.status_code != 200:
                logger.warning(f"Google Books API returned status {response.status_code} for '{title}'")
                return None
            
            data = response.json()
            items = data.get("items", [])
            
            if not items:
                logger.warning(f"No results found in Google Books API for '{title}'")
                return None
            
            volume = items[0]
            volume_info = volume.get("volumeInfo", {})
            
            book_data = {
                "google_volume_id": volume.get("id"),
                "title": volume_info.get("title"),
                "authors": volume_info.get("authors"),
                "page_count": volume_info.get("pageCount"),
                "thumbnail_url": volume_info.get("imageLinks", {}).get("thumbnail")
            }
            logger.info(f"Successfully fetched book data from Google Books: {book_data.get('title')}")
            return book_data
            
    except httpx.RequestError as e:
        logger.error(f"Request error fetching from Google Books API for '{title}': {str(e)}", exc_info=True)
        return None


async def get_book_by_id(db: AsyncSession, book_id: uuid.UUID) -> Optional[Book]:
    """Get book by ID."""
    stmt = select(Book).where(Book.id == book_id)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()
