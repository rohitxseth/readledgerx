from sqlalchemy.ext.asyncio import AsyncConnection
from app.repositories import ReadingRepository, BookRepository
from app.schemas.domain import ReadingSession, BookProgress
from datetime import datetime
import uuid as uuid_module
import logging

logger = logging.getLogger(__name__)


class ReadingService:
    def __init__(self, conn: AsyncConnection):
        self.reading_repo = ReadingRepository(conn)
        self.book_repo = BookRepository(conn)

    async def add_reading_session(
        self,
        user_id: uuid_module.UUID,
        book_id: uuid_module.UUID,
        pages_read: int,
        session_date: datetime | None = None,
    ) -> ReadingSession:
        logger.info(f"Creating reading session: {pages_read} pages")
        return await self.reading_repo.create_session(
            user_id, book_id, pages_read, session_date
        )

    async def get_book_progress(
        self, user_id: uuid_module.UUID, book_id: uuid_module.UUID
    ) -> BookProgress | None:
        return await self.reading_repo.get_book_progress(user_id, book_id)

    async def get_all_progress(self, user_id: uuid_module.UUID) -> list[BookProgress]:
        return await self.reading_repo.get_all_progress(user_id)

    async def reduce_reading_progress(
        self,
        user_id: uuid_module.UUID,
        book_id: uuid_module.UUID,
        pages_to_reduce: int,
        session_date: datetime | None = None,
    ) -> dict:
        """Reduce reading progress by specified number of pages"""
        logger.info(f"Reducing reading progress: {pages_to_reduce} pages")
        return await self.reading_repo.reduce_reading_progress(
            user_id, book_id, pages_to_reduce, session_date
        )

    async def set_reading_progress(
        self,
        user_id: uuid_module.UUID,
        book_id: uuid_module.UUID,
        target_pages: int,
        session_date: datetime | None = None,
    ) -> dict:
        """Set reading progress to an absolute page number"""
        logger.info(f"Setting reading progress to: {target_pages} pages")
        return await self.reading_repo.set_reading_progress(
            user_id, book_id, target_pages, session_date
        )

    async def remove_book_tracking(
        self, user_id: uuid_module.UUID, book_id: uuid_module.UUID
    ) -> int:
        """Remove all reading sessions for a book (stop tracking)"""
        logger.info(f"Removing book tracking")
        return await self.reading_repo.remove_book_tracking(user_id, book_id)
