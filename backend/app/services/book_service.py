import uuid
import logging
import httpx
from typing import Optional
from sqlalchemy import select, insert
from sqlalchemy.ext.asyncio import AsyncConnection
from app.models import books

logger = logging.getLogger(__name__)

GOOGLE_BOOKS_API_URL = "https://www.googleapis.com/books/v1/volumes"


async def resolve_book(conn: AsyncConnection, book_title: str) -> dict:
    """
    Find book by title or create new book record.
    Returns book as dict with columns from books table.
    Searches Google Books API if not found locally.
    """
    # Query for existing book (case-insensitive)
    stmt = select(books).where(books.c.title.ilike(book_title))
    result = await conn.execute(stmt)
    book_row = result.first()

    if book_row:
        return dict(book_row._mapping)

    # Fetch from Google Books API
    book_data = await fetch_from_google_books(book_title)

    if book_data:
        # Insert with Google Books metadata
        stmt = (
            insert(books)
            .values(
                google_volume_id=book_data.get("google_volume_id"),
                title=book_data.get("title", book_title),
                authors=book_data.get("authors"),
                page_count=book_data.get("page_count"),
                thumbnail_url=book_data.get("thumbnail_url"),
                published_year=book_data.get("published_year"),
            )
            .returning(books)
        )
        result = await conn.execute(stmt)
        new_book = result.first()
        return dict(new_book._mapping)

    # Fallback: create minimal book record
    stmt = (
        insert(books)
        .values(
            google_volume_id=f"manual-{uuid.uuid4()}",  # Generate unique ID for manual entries
            title=book_title,
        )
        .returning(books)
    )
    result = await conn.execute(stmt)
    new_book = result.first()
    return dict(new_book._mapping)


async def fetch_from_google_books(title: str) -> Optional[dict]:
    """Fetch book metadata from Google Books API."""
    params = {"q": f"intitle:{title}", "maxResults": 1}

    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(
                GOOGLE_BOOKS_API_URL, params=params, timeout=10.0
            )

            if response.status_code != 200:
                return None

            data = response.json()
            items = data.get("items", [])

            if not items:
                return None

            volume = items[0]
            volume_info = volume.get("volumeInfo", {})

            published_date = volume_info.get("publishedDate", "")
            published_year = None
            if published_date:
                try:
                    published_year = int(published_date[:4])
                except (ValueError, IndexError):
                    pass

            return {
                "google_volume_id": volume.get("id"),
                "title": volume_info.get("title"),
                "authors": volume_info.get("authors"),
                "page_count": volume_info.get("pageCount"),
                "thumbnail_url": volume_info.get("imageLinks", {}).get("thumbnail"),
                "published_year": published_year,
            }

    except httpx.RequestError:
        return None


async def get_book_by_id(conn: AsyncConnection, book_id: uuid.UUID) -> Optional[dict]:
    """Get book by UUID. Returns dict or None."""
    stmt = select(books).where(books.c.id == book_id)
    result = await conn.execute(stmt)
    book_row = result.first()
    return dict(book_row._mapping) if book_row else None
