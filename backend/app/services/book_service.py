import uuid
import logging
import httpx
from typing import Optional
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession
from app.models import Book

logger = logging.getLogger(__name__)

GOOGLE_BOOKS_API_URL = "https://www.googleapis.com/books/v1/volumes"


async def resolve_book(db: AsyncSession, book_title: str) -> Book:
    stmt = select(Book).where(func.lower(Book.title) == book_title.lower())
    result = await db.execute(stmt)
    book = result.scalar_one_or_none()

    if book:
        return book

    book_data = await fetch_from_google_books(book_title)

    if book_data:
        book = Book(
            id=uuid.uuid4(),
            google_volume_id=book_data.get("google_volume_id"),
            title=book_data.get("title", book_title),
            authors=book_data.get("authors"),
            page_count=book_data.get("page_count"),
            thumbnail_url=book_data.get("thumbnail_url"),
        )
        db.add(book)
        await db.commit()
        await db.refresh(book)
        return book

    book = Book(id=uuid.uuid4(), title=book_title)
    db.add(book)
    await db.commit()
    await db.refresh(book)
    return book


async def fetch_from_google_books(title: str) -> Optional[dict]:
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

            return {
                "google_volume_id": volume.get("id"),
                "title": volume_info.get("title"),
                "authors": volume_info.get("authors"),
                "page_count": volume_info.get("pageCount"),
                "thumbnail_url": volume_info.get("imageLinks", {}).get("thumbnail"),
            }

    except httpx.RequestError:
        return None


async def get_book_by_id(db: AsyncSession, book_id: uuid.UUID) -> Optional[Book]:
    stmt = select(Book).where(Book.id == book_id)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()
