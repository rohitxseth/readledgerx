from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

GUEST_DOMAIN = "@guest.readledger.in"


class User(BaseModel):
    id: UUID
    email: str
    created_at: datetime
    name: str | None = None

    @property
    def is_guest(self) -> bool:
        return self.email.endswith(GUEST_DOMAIN)

    @property
    def usage_id(self) -> str:
        return self.email.partition("+")[0] if self.is_guest else str(self.id)


class LoginCode(BaseModel):
    code_hash: str
    sent_at: datetime
    wrong_guesses: int = 0


class Book(BaseModel):
    id: UUID
    title: str
    authors: list[str] = Field(default_factory=list)
    page_count: int = 0
    published_date: str | None = None
    description: str | None = None
    thumbnail_url: str | None = None
    google_books_id: str | None = None
    subtitle: str | None = None
    categories: list[str] = Field(default_factory=list)


class ReadingSession(BaseModel):
    id: UUID
    user_id: UUID
    book_id: UUID
    pages_read: int
    session_date: datetime
    created_at: datetime


class BookProgress(BaseModel):
    book_id: UUID
    title: str
    authors: list[str]
    total_pages: int
    pages_read: int
    progress_percentage: float
    last_read_date: datetime
    # read_on is a DATE, so it can't order two books read the same day.
    # created_at carries the sub-day ordering needed to break that tie.
    last_session_at: datetime | None = None
    thumbnail_url: str | None = None
    google_books_id: str | None = None


class NormalizedQuery(BaseModel):
    title: str = Field(
        description="The formal title of the book. "
        "E.g., 'harry potter 1' -> 'Harry Potter and the Sorcerer\\'s Stone'. "
        "If it is already formal, leave it as is."
    )
    author: str | None = Field(
        description="Who wrote it, if the query says so or you know."
    )
    is_valid_book_query: bool = Field(
        description="True if the user's query seems to be requesting a book, False if it's completely unrelated."
    )


LogAction = Literal["add", "set", "reduce", "replace", "delete_entry", "remove"]
ProgressFilter = Literal["completed", "in_progress", "not_started"]
ProgressSort = Literal["pages_read", "percent_complete", "last_read"]
StatsPeriod = Literal[
    "today",
    "yesterday",
    "this_week",
    "last_week",
    "this_month",
    "last_month",
    "this_year",
    "all_time",
]


class DailyPages(BaseModel):
    title: str
    read_on: date
    pages: int


class EntryRef(BaseModel):
    book_id: UUID | None = None
    pages: int | None = None
    read_on: date | None = None


class LoggedEntry(BaseModel):
    book: Book
    pages: int
    read_on: date

    def __str__(self) -> str:
        day = f"{self.read_on.day} {self.read_on:%B}"
        return f"{self.pages} pages of '{self.book.title}' for {day}"


# The outcomes below are returned by ReadingService and serialised as-is by the
# REST API, so the chat agent and REST clients get the same result for the
# same operation.


class TrackingResult(BaseModel):
    book: Book
    progress: BookProgress
    created: bool  # False when the book was already tracked
    pages_logged: int = 0


class ReadingLogResult(BaseModel):
    action: LogAction
    book: Book
    pages: int  # after converting a percentage to pages
    pages_reduced: int | None = None  # can be less than asked for
    sessions_removed: int | None = None
    progress: BookProgress | None = None  # None once the book is untracked
    restored: BookProgress | None = None
    corrected: LoggedEntry | None = None  # as it was, if it wasn't the last one


class BookPages(BaseModel):
    title: str
    pages: int


class Forecast(BaseModel):
    pages_left: int
    pages_per_day: int
    days: int
    finish_on: date


class ReadingStats(BaseModel):
    period: StatsPeriod
    pages: int
    days_read: int
    pages_per_day: int
    books: list[BookPages]
    progress: BookProgress | None = None
    forecast: Forecast | None = None


class UndoneChange(BaseModel):
    action: LogAction
    book_id: UUID
    session: ReadingSession | None = None


class UndoResult(BaseModel):
    action: LogAction
    session: ReadingSession | None = None
    book: Book
    progress: BookProgress | None = None  # None if it was the book's only entry
