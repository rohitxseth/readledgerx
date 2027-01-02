from contextlib import AbstractAsyncContextManager
from datetime import date, datetime
from typing import Protocol, runtime_checkable
from uuid import UUID

from app.schemas.models import (
    Book,
    BookProgress,
    DailyPages,
    LoginCode,
    ReadingSession,
    UndoneChange,
    User,
)


@runtime_checkable
class IUserRepository(Protocol):
    async def get_by_id(self, user_id: UUID) -> User | None: ...
    async def get_by_email(self, email: str) -> User | None: ...
    async def create(self, email: str, name: str | None) -> User: ...
    async def record_login(self, user_id: UUID, name: str) -> None: ...
    async def delete_created_before(
        self, cutoff: datetime, email_domain: str
    ) -> None: ...


@runtime_checkable
class ILoginCodeRepository(Protocol):
    async def get(self, email: str) -> LoginCode | None: ...
    async def save(self, email: str, code: LoginCode) -> None: ...
    async def add_wrong_guess(self, email: str) -> None: ...
    async def delete(self, email: str) -> None: ...
    async def delete_sent_before(self, cutoff: datetime) -> None: ...


@runtime_checkable
class IAuditRepository(Protocol):
    async def record(self, user_id: UUID, action: str, details: dict) -> None: ...


@runtime_checkable
class IBookRepository(Protocol):
    async def get_by_id(self, book_id: UUID) -> Book | None: ...
    async def get_by_title(self, title: str) -> list[Book]: ...
    async def get_tracked(self, user_id: UUID) -> list[Book]: ...
    async def get_by_google_volume_id(self, google_volume_id: str) -> Book | None: ...
    async def save(self, book: Book) -> Book: ...


@runtime_checkable
class IReadingRepository(Protocol):
    async def create_session(
        self,
        user_id: UUID,
        book_id: UUID,
        pages_read: int,
        session_date: date | None = None,
    ) -> ReadingSession: ...

    async def get_book_progress(
        self, user_id: UUID, book_id: UUID
    ) -> BookProgress | None: ...

    async def get_all_progress(self, user_id: UUID) -> list[BookProgress]: ...

    async def get_recent_sessions(
        self, user_id: UUID, limit: int
    ) -> list[ReadingSession]: ...

    async def get_daily_pages(
        self,
        user_id: UUID,
        start: date | None,
        end: date,
        book_id: UUID | None = None,
    ) -> list[DailyPages]: ...

    async def reduce_reading_progress(
        self, user_id: UUID, book_id: UUID, pages_to_reduce: int
    ) -> int: ...

    async def set_reading_progress(
        self,
        user_id: UUID,
        book_id: UUID,
        target_pages: int,
        session_date: date | None = None,
    ) -> None: ...

    async def remove_book_tracking(self, user_id: UUID, book_id: UUID) -> int: ...

    async def undo_last_change(self, user_id: UUID) -> UndoneChange | None: ...

    async def correct_session(
        self, session_id: UUID, book_id: UUID, pages: int, read_on: date
    ) -> None: ...

    async def delete_session(self, session_id: UUID) -> None: ...

    def atomic(self) -> AbstractAsyncContextManager: ...
