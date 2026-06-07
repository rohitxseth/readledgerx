"""
ReadingService — orchestrates reading session and progress operations.
"""

import uuid as uuid_module
import logging
from datetime import datetime

from app.interfaces.repository_interfaces import IReadingRepository, IBookRepository
from app.schemas.models import ReadingSession, BookProgress

logger = logging.getLogger(__name__)


class ReadingService:
    def __init__(
        self,
        reading_repo: IReadingRepository,
        book_repo: IBookRepository,
    ):
        self.reading_repo = reading_repo
        self.book_repo = book_repo

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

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

    async def get_all_progress(
        self, user_id: uuid_module.UUID
    ) -> list[BookProgress]:
        return await self.reading_repo.get_all_progress(user_id)

    async def reduce_reading_progress(
        self,
        user_id: uuid_module.UUID,
        book_id: uuid_module.UUID,
        pages_to_reduce: int,
        session_date: datetime | None = None,
    ) -> dict:
        """Reduce reading progress by specified number of pages."""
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
        """Set reading progress to an absolute page number."""
        logger.info(f"Setting reading progress to: {target_pages} pages")
        return await self.reading_repo.set_reading_progress(
            user_id, book_id, target_pages, session_date
        )

    async def remove_book_tracking(
        self, user_id: uuid_module.UUID, book_id: uuid_module.UUID
    ) -> int:
        """Remove all reading sessions for a book (stop tracking)."""
        logger.info("Removing book tracking")
        return await self.reading_repo.remove_book_tracking(user_id, book_id)
