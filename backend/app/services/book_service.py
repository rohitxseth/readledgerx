import uuid
import logging
import httpx
from typing import Optional, Union
from sqlalchemy import select, insert
from sqlalchemy.ext.asyncio import AsyncConnection
from app.models import books

logger = logging.getLogger(__name__)

GOOGLE_BOOKS_API_URL = "https://www.googleapis.com/books/v1/volumes"


def _transform_volume(volume: dict) -> dict:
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
        "subtitle": volume_info.get("subtitle"),
        "authors": volume_info.get("authors"),
        "published_year": published_year,
        "description": volume_info.get("description"),
        "page_count": volume_info.get("pageCount"),
        "categories": volume_info.get("categories"),
        "thumbnail_url": volume_info.get("imageLinks", {}).get("thumbnail"),
        "language": volume_info.get("language"),
    }


async def resolve_book(conn: AsyncConnection, book_title: str) -> dict:
    stmt = select(books).where(books.c.title.ilike(book_title))
    result = await conn.execute(stmt)
    book_row = result.first()

    if book_row:
        return dict(book_row._mapping)

    book_data = await fetch_from_google_books(query=f"intitle:{book_title}")

    if book_data and not isinstance(book_data, dict) or "books" in book_data:

        books_list = book_data.get("books", []) if isinstance(book_data, dict) else []
        book_data = books_list[0] if books_list else None

    if book_data:
        stmt = (
            insert(books)
            .values(
                google_volume_id=book_data.get("google_volume_id"),
                title=book_data.get("title", book_title),
                subtitle=book_data.get("subtitle"),
                authors=book_data.get("authors"),
                published_year=book_data.get("published_year"),
                description=book_data.get("description"),
                page_count=book_data.get("page_count"),
                categories=book_data.get("categories"),
                thumbnail_url=book_data.get("thumbnail_url"),
                language=book_data.get("language"),
            )
            .returning(books)
        )
        result = await conn.execute(stmt)
        new_book = result.first()
        return dict(new_book._mapping)

    stmt = (
        insert(books)
        .values(
            google_volume_id=f"manual-{uuid.uuid4()}",
            title=book_title,
        )
        .returning(books)
    )
    result = await conn.execute(stmt)
    new_book = result.first()
    return dict(new_book._mapping)


async def fetch_from_google_books(
    query: str,
    volume_id: Optional[str] = None,
    max_results: int = 10,
    language: str = "en",
) -> Optional[Union[dict, list]]:
    try:
        async with httpx.AsyncClient() as client:
            if volume_id:
                url = f"{GOOGLE_BOOKS_API_URL}/{volume_id}"
                response = await client.get(url, timeout=10.0)

                if response.status_code != 200:
                    return None

                volume = response.json()
                return _transform_volume(volume)
            else:
                params = {
                    "q": query,
                    "maxResults": max_results,
                    "langRestrict": language,
                }

                response = await client.get(
                    GOOGLE_BOOKS_API_URL, params=params, timeout=10.0
                )

                if response.status_code != 200:
                    return None

                data = response.json()
                items = data.get("items", [])

                if not items:
                    return {"total_books": 0, "books": []}

                transformed_books = [_transform_volume(item) for item in items]

                return {
                    "total_books": data.get("totalItems", 0),
                    "books": transformed_books,
                }

    except httpx.RequestError as e:
        logger.error(f"Error fetching from Google Books API: {e}")
        return None


async def get_book_by_id(conn: AsyncConnection, book_id: uuid.UUID) -> Optional[dict]:
    stmt = select(books).where(books.c.id == book_id)
    result = await conn.execute(stmt)
    book_row = result.first()
    return dict(book_row._mapping) if book_row else None
