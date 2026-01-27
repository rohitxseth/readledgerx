from sqlalchemy.ext.asyncio import AsyncConnection
from app.repositories import ReadingRepository, BookRepository
from app.domain import ReadingSession, BookProgress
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

    async def get_monthly_summary(
        self, user_id: uuid_module.UUID, year: int, month: int
    ) -> dict:
        return await self.reading_repo.get_monthly_summary(user_id, year, month)

    async def get_recent_sessions(
        self, user_id: uuid_module.UUID, limit: int = 10
    ) -> list[ReadingSession]:
        return await self.reading_repo.get_recent_sessions(user_id, limit)
