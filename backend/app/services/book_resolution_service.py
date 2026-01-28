from sqlalchemy.ext.asyncio import AsyncConnection
from app.repositories import BookRepository
from app.integrations.google_books import GoogleBooksClient
from app.domain import Book
import logging

logger = logging.getLogger(__name__)


class BookService:
    def __init__(self, conn: AsyncConnection):
        self.repo = BookRepository(conn)
        self.google_client = GoogleBooksClient()

    async def resolve_book(self, title: str) -> Book | None:
        existing_book = await self.repo.get_by_title(title)
        if existing_book:
            logger.info(f"Book found in database: '{existing_book.title}'")
            logger.debug(f"[DEBUG-TEMP] DB book_id={existing_book.id}")
            return existing_book

        logger.info(f"Book not in database, searching Google Books: '{title}'")
        logger.debug(f"[DEBUG-TEMP] Calling Google Books API")
        google_book = await self.google_client.search_by_title(title)
        if not google_book:
            logger.warning(f"Book not found on Google Books: '{title}'")
            return None

        existing_by_volume_id = await self.repo.get_by_google_volume_id(
            google_book.google_books_id
        )
        if existing_by_volume_id:
            logger.info(
                f"Book already exists in database by volume ID: '{existing_by_volume_id.title}'"
            )
            return existing_by_volume_id

        logger.info(f"Saving book to database: '{google_book.title}'")
        saved_book = await self.repo.create(google_book)
        logger.info(
            f"Book saved successfully: '{saved_book.title}' (ID: {saved_book.id})"
        )
        return saved_book
