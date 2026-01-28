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
        # TEMP DEBUG: Log book resolution start
        logger.debug(f"📚 resolve_book called with title: '{title}'")
        logger.debug("Checking local database...")

        existing_book = await self.repo.get_by_title(title)

        if existing_book:
            logger.info(f"Book found in database: '{existing_book.title}'")
            logger.debug(f"✓ Book ID: {existing_book.id}")
            logger.debug(f"  Author: {existing_book.author}")
            logger.debug(f"  Total pages: {existing_book.total_pages}")
            return existing_book

        logger.info(f"Book not in database, searching Google Books: '{title}'")
        logger.debug("Calling Google Books API...")
        google_book = await self.google_client.search_by_title(title)

        if not google_book:
            logger.warning(f"Book not found on Google Books: '{title}'")
            logger.debug("❌ Google Books search returned no results")
            return None

        logger.debug(
            f"✓ Google Books result: '{google_book.title}' by {google_book.author}"
        )
