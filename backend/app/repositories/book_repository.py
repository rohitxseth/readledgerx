from sqlalchemy.ext.asyncio import AsyncConnection
from sqlalchemy import select, insert, func
from app.models import books
from app.domain import Book
import uuid as uuid_module
import logging

logger = logging.getLogger(__name__)


class BookRepository:
    def __init__(self, conn: AsyncConnection):
        self.conn = conn

    async def get_by_id(self, book_id: uuid_module.UUID) -> Book | None:
        stmt = select(books).where(books.c.id == book_id)
        result = await self.conn.execute(stmt)
        row = result.first()
        return Book.from_db(dict(row._mapping)) if row else None

    async def get_by_title(self, title: str) -> Book | None:
        # TEMP DEBUG: Log database query
        logger.debug(f"💾 Querying database for book title: '{title}'")
        search_pattern = f"%{title.lower()}%"
        logger.debug(f"Search pattern: '{search_pattern}'")

        stmt = select(books).where(func.lower(books.c.title).like(search_pattern))
        logger.debug(f"SQL query prepared")

        result = await self.conn.execute(stmt)
        logger.debug("Query executed")

        row = result.first()
        logger.debug(f"Result row: {row is not None}")

        if row:
            book = Book.from_db(dict(row._mapping))
            logger.debug(f"✓ Book found: '{book.title}'")
            return book
        else:
            logger.debug("No matching book found in database")
            return None
