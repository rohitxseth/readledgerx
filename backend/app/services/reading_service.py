from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from math import ceil
from statistics import median_low
from typing import get_args
from uuid import UUID

from app.core.exceptions import (
    BusinessLogicError,
    EntityNotFoundError,
    UnclearEntryError,
)
from app.interfaces.repository_interfaces import IBookRepository, IReadingRepository
from app.schemas.models import (
    Book,
    BookPages,
    BookProgress,
    EntryRef,
    Forecast,
    LogAction,
    LoggedEntry,
    ProgressFilter,
    ProgressSort,
    ReadingLogResult,
    ReadingSession,
    ReadingStats,
    StatsPeriod,
    TrackingResult,
    UndoResult,
)

_MAX_PAGES = 100_000
_RECENT_SESSIONS = 100
_SEARCHED_SESSIONS = 1000
_LONGEST_SITTING = 100
_USUAL_SITTINGS = 5
_MAX_CHOICES = 3
PACE_DAYS = 14


def _parts(entry: EntryRef | ReadingSession) -> set[tuple]:
    if isinstance(entry, ReadingSession):
        entry = EntryRef(
            book_id=entry.book_id,
            pages=entry.pages_read,
            read_on=entry.session_date.date(),
        )
    return set(entry.model_dump(exclude_none=True).items())


def _closest(sessions: list[ReadingSession], entry: EntryRef) -> list[ReadingSession]:
    differences = [len(_parts(entry) - _parts(session)) for session in sessions]
    fewest = min(differences, default=0)
    return [s for s, n in zip(sessions, differences, strict=True) if n == fewest]


class ReadingService:
    _SORT_KEYS = {
        "pages_read": lambda p: p.pages_read,
        "percent_complete": lambda p: p.progress_percentage,
        "last_read": lambda p: (
            p.last_read_date,
            p.last_session_at.timestamp() if p.last_session_at else 0.0,
        ),
    }

    def __init__(self, reading_repo: IReadingRepository, book_repo: IBookRepository):
        self.reading_repo = reading_repo
        self.book_repo = book_repo

    async def add_reading_session(
        self,
        user_id: UUID,
        book_id: UUID,
        pages_read: int,
        session_date: date | None = None,
    ) -> ReadingSession:
        self._validate_pages(pages_read)
        if pages_read > 0:
            await self._require_room(user_id, book_id, pages_read)
        return await self.reading_repo.create_session(
            user_id, book_id, pages_read, session_date
        )

    async def get_book_progress(
        self, user_id: UUID, book_id: UUID
    ) -> BookProgress | None:
        return await self.reading_repo.get_book_progress(user_id, book_id)

    async def get_all_progress(
        self,
        user_id: UUID,
        filter_by: ProgressFilter | str | None = None,
        sort_by: ProgressSort | str | None = None,
        limit: int | None = None,
    ) -> list[BookProgress]:
        progress = await self.reading_repo.get_all_progress(user_id)

        if filter_by == "completed":
            progress = [p for p in progress if p.progress_percentage >= 100]
        elif filter_by == "in_progress":
            progress = [p for p in progress if 0 < p.progress_percentage < 100]
        elif filter_by == "not_started":
            progress = [p for p in progress if p.progress_percentage == 0]

        sort_key = self._SORT_KEYS.get(sort_by)
        if sort_key:
            progress = sorted(progress, key=sort_key, reverse=True)

        if limit is not None and limit > 0:
            progress = progress[:limit]
        return progress

    async def get_usual_pages(self, user_id: UUID) -> dict[UUID, int]:
        recent = await self.reading_repo.get_recent_sessions(user_id, _RECENT_SESSIONS)
        pages_by_book = defaultdict(list)
        for session in recent:
            if session.pages_read <= _LONGEST_SITTING:
                pages_by_book[session.book_id].append(session.pages_read)
        return {
            book_id: max(5, 5 * round(median_low(pages[:_USUAL_SITTINGS]) / 5))
            for book_id, pages in pages_by_book.items()
        }

    async def set_reading_progress(
        self,
        user_id: UUID,
        book_id: UUID,
        target_pages: int,
        session_date: date | None = None,
    ) -> None:
        book = await self.book_repo.get_by_id(book_id)
        if book and book.page_count > 0 and target_pages > book.page_count:
            raise BusinessLogicError(
                f"'{book.title}' only has {book.page_count} pages. "
                f"Can't set progress to page {target_pages}."
            )
        await self.reading_repo.set_reading_progress(
            user_id, book_id, target_pages, session_date
        )

    async def start_tracking(
        self, user_id: UUID, book_id: UUID, pages: int = 0
    ) -> TrackingResult:
        book = await self._require_book(book_id)
        existing = await self.reading_repo.get_book_progress(user_id, book_id)

        if existing and pages == 0:
            return TrackingResult(book=book, progress=existing, created=False)

        await self.add_reading_session(user_id, book_id, pages)
        progress = await self.reading_repo.get_book_progress(user_id, book_id)
        return TrackingResult(
            book=book, progress=progress, created=existing is None, pages_logged=pages
        )

    async def log_reading(
        self,
        user_id: UUID,
        book_id: UUID,
        *,
        action: LogAction = "add",
        pages: int | None = None,
        percentage: float | None = None,
        pages_left: int | None = None,
        on_page: int | None = None,
        session_date: date | None = None,
        entry: EntryRef | None = None,
    ) -> ReadingLogResult:
        if action not in get_args(LogAction):
            raise BusinessLogicError(f"Unknown action '{action}'.")
        self._validate_day(session_date)
        says_where = not (percentage is pages_left is on_page is None)
        if action == "replace" and entry and pages is None and says_where:
            action = "set"
        elif action == "replace" and entry:
            right = EntryRef(book_id=book_id, pages=pages, read_on=session_date)
            session = await self._find_entry(user_id, entry, right)
            return await self._correct(session, right)
        elif action == "replace":
            return await self._replace_last_log(
                user_id, book_id, pages, percentage, pages_left, on_page, session_date
            )
        book = await self._require_book(book_id)
        if action == "remove":
            removed = await self.reading_repo.remove_book_tracking(user_id, book_id)
            return ReadingLogResult(
                action=action, book=book, pages=0, sessions_removed=removed
            )

        if pages_left is not None:
            action, pages = "set", self._page_reached(book, pages_left)
        elif on_page is not None and (pages is None or action == "set"):
            action, pages = "set", on_page

        amount = self._amount(book, action, pages, percentage)
        pages_reduced = None

        if action == "add":
            await self.add_reading_session(user_id, book_id, amount, session_date)
        elif action == "set":
            await self.set_reading_progress(user_id, book_id, amount, session_date)
        else:
            await self._require_progress(user_id, book)
            pages_reduced = await self.reading_repo.reduce_reading_progress(
                user_id, book_id, amount
            )

        return ReadingLogResult(
            action=action,
            book=book,
            pages=amount,
            pages_reduced=pages_reduced,
            progress=await self.reading_repo.get_book_progress(user_id, book_id),
        )

    async def _replace_last_log(
        self,
        user_id: UUID,
        book_id: UUID,
        pages: int | None,
        percentage: float | None,
        pages_left: int | None,
        on_page: int | None,
        session_date: date | None,
    ) -> ReadingLogResult:
        async with self.reading_repo.atomic():
            undone = await self.undo_last_log(user_id)
            if undone.action == "replace" and not (percentage or pages_left or on_page):
                right = EntryRef(book_id=book_id, pages=pages, read_on=session_date)
                return await self._correct(undone.session, right)
            only_added = undone.session and not undone.session.pages_read
            if only_added and not (pages or percentage or pages_left or on_page):
                added = await self.start_tracking(user_id, book_id)
                return ReadingLogResult(
                    action="replace", book=added.book, pages=0, progress=added.progress
                )
            wrong_book = undone.book.id != book_id
            action = "add" if percentage is None else "set"
            if undone.action == "reduce" and pages:
                action = "reduce"
            elif undone.action == "remove" and not (pages or percentage or pages_left):
                now = await self.reading_repo.get_book_progress(user_id, book_id)
                here = now.pages_read if now else 0
                if not wrong_book:
                    on_page = on_page or here
                elif on_page in (None, 0, here):
                    action = "remove"
            result = await self.log_reading(
                user_id,
                book_id,
                action=action,
                pages=pages,
                percentage=percentage,
                pages_left=pages_left,
                on_page=on_page,
                session_date=session_date
                or (undone.session and undone.session.session_date.date()),
            )
        put_back = wrong_book and undone.session is None
        return result.model_copy(
            update={
                "action": action if action in ("reduce", "remove") else "replace",
                "restored": undone.progress if put_back else None,
            }
        )

    async def _correct(
        self, session: ReadingSession, right: EntryRef
    ) -> ReadingLogResult:
        was = await self._logged(session)
        book = await self._require_book(right.book_id)
        pages = session.pages_read if right.pages is None else right.pages
        self._amount(book, "add", pages, None)
        freed = session.pages_read if session.book_id == book.id else 0
        await self._require_room(session.user_id, book.id, pages, freed)
        await self.reading_repo.correct_session(
            session.id, book.id, pages, right.read_on or was.read_on
        )
        return ReadingLogResult(
            action="replace",
            book=book,
            pages=pages,
            progress=await self.reading_repo.get_book_progress(
                session.user_id, book.id
            ),
            corrected=was,
        )

    async def delete_entry(self, user_id: UUID, entry: EntryRef) -> UndoResult:
        session = await self._find_entry(user_id, entry)
        await self.reading_repo.delete_session(session.id)
        return await self._undone(user_id, "add", session.book_id, session)

    async def undo_last_log(self, user_id: UUID) -> UndoResult:
        change = await self.reading_repo.undo_last_change(user_id)
        if change is None:
            raise EntityNotFoundError(
                "There's nothing to undo — no reading has been logged yet."
            )
        return await self._undone(
            user_id, change.action, change.book_id, change.session
        )

    async def _undone(
        self,
        user_id: UUID,
        action: LogAction,
        book_id: UUID,
        session: ReadingSession | None,
    ) -> UndoResult:
        return UndoResult(
            action=action,
            session=session,
            book=await self.book_repo.get_by_id(book_id),
            progress=await self.reading_repo.get_book_progress(user_id, book_id),
        )

    async def _find_entry(
        self, user_id: UUID, entry: EntryRef, right: EntryRef | None = None
    ) -> ReadingSession:
        sessions = await self.reading_repo.get_recent_sessions(
            user_id, _SEARCHED_SESSIONS
        )
        if not sessions:
            raise EntityNotFoundError("No pages have been logged yet.")

        fitting = [s for s in sessions if _parts(entry) <= _parts(s)]
        if right:
            wrong = [s for s in fitting if not _parts(right) <= _parts(s)]
            fitting = _closest(wrong, right)
        elif fitting[:1] == sessions[:1] and entry.pages is entry.read_on is None:
            return fitting[0]
        if len({frozenset(_parts(s)) for s in fitting}) == 1:
            return fitting[0]

        book_id = entry.book_id or (right and right.book_id)
        close = fitting or _closest(
            sessions, entry.model_copy(update={"book_id": book_id})
        )
        choices = [await self._logged(session) for session in close[:_MAX_CHOICES]]
        raise UnclearEntryError(
            f"{'More than one entry fits' if fitting else 'No entry fits that'}. "
            f"{'These are the latest' if fitting else 'The closest'}: "
            f"{'; '.join(map(str, choices))}. "
            f"{'Which one do you mean?' if choices[1:] else 'Is that the one?'}",
            choices,
        )

    async def _logged(self, session: ReadingSession) -> LoggedEntry:
        return LoggedEntry(
            book=await self._require_book(session.book_id),
            pages=session.pages_read,
            read_on=session.session_date.date(),
        )

    async def get_stats(
        self,
        user_id: UUID,
        period: StatsPeriod = "this_week",
        book_id: UUID | None = None,
        pages_per_day: int | None = None,
        finish_by: date | None = None,
    ) -> ReadingStats:
        today = datetime.now(UTC).date()
        if period not in get_args(StatsPeriod):
            raise BusinessLogicError(f"Unknown period '{period}'.")
        if pages_per_day:
            self._validate_pages(pages_per_day)
        if finish_by and finish_by < today:
            raise BusinessLogicError("A finish date can't be in the past.")

        progress = None
        if book_id:
            book = await self._require_book(book_id)
            progress = await self._require_progress(user_id, book)

        start, end = self._period_bounds(period, today)
        daily = await self.reading_repo.get_daily_pages(user_id, start, end, book_id)

        pages_by_book = Counter()
        for day in daily:
            pages_by_book[day.title] += day.pages
        pages = pages_by_book.total()
        first_day = start or min((day.read_on for day in daily), default=end)

        forecast = None
        if progress:
            pace = pages_per_day or await self._recent_pace(user_id, book_id, today)
            forecast = self._forecast(progress, today, pace, finish_by)

        return ReadingStats(
            period=period,
            pages=pages,
            days_read=len({day.read_on for day in daily}),
            pages_per_day=round(pages / ((end - first_day).days + 1)),
            books=[
                BookPages(title=title, pages=total)
                for title, total in pages_by_book.most_common()
            ],
            progress=progress,
            forecast=forecast,
        )

    async def _require_book(self, book_id: UUID) -> Book:
        book = await self.book_repo.get_by_id(book_id)
        if book is None:
            raise EntityNotFoundError("Book not found.")
        return book

    async def _require_room(
        self, user_id: UUID, book_id: UUID, pages: int, freed: int = 0
    ) -> None:
        book = await self.book_repo.get_by_id(book_id)
        if not book or book.page_count <= 0:
            return
        progress = await self.reading_repo.get_book_progress(user_id, book_id)
        already_read = (progress.pages_read if progress else 0) - freed
        remaining = book.page_count - already_read

        if remaining <= 0:
            raise BusinessLogicError(
                f"You've already finished '{book.title}' ({book.page_count} pages). "
                f"Use 'set' to adjust your progress."
            )
        if pages > remaining:
            raise BusinessLogicError(
                f"'{book.title}' only has {remaining} pages left "
                f"({already_read}/{book.page_count} read). "
                f"Try logging {remaining} pages instead."
            )

    async def _require_progress(self, user_id: UUID, book: Book) -> BookProgress:
        progress = await self.reading_repo.get_book_progress(user_id, book.id)
        if progress is None:
            raise BusinessLogicError(
                f"No pages have been logged for '{book.title}' yet."
            )
        return progress

    @staticmethod
    def _period_bounds(period: StatsPeriod, today: date) -> tuple[date | None, date]:
        day = timedelta(days=1)
        monday = today - today.weekday() * day
        month = today.replace(day=1)
        return {
            "today": (today, today),
            "yesterday": (today - day, today - day),
            "this_week": (monday, today),
            "last_week": (monday - 7 * day, monday - day),
            "this_month": (month, today),
            "last_month": ((month - day).replace(day=1), month - day),
            "this_year": (month.replace(month=1), today),
            "all_time": (None, today),
        }[period]

    async def _recent_pace(self, user_id: UUID, book_id: UUID, today: date) -> float:
        since = today - timedelta(days=PACE_DAYS - 1)
        recent = await self.reading_repo.get_daily_pages(user_id, since, today, book_id)
        if not recent:
            return 0
        days = (today - min(day.read_on for day in recent)).days + 1
        return sum(day.pages for day in recent) / days

    @staticmethod
    def _forecast(
        progress: BookProgress, today: date, pace: float, finish_by: date | None
    ) -> Forecast | None:
        pages_left = progress.total_pages - progress.pages_read
        if finish_by:
            pace = pages_left / max(1, (finish_by - today).days)
        if pages_left <= 0 or not pace:
            return None
        days = ceil(pages_left / pace)
        read_today = progress.pages_read > 0 and progress.last_read_date.date() >= today
        last_day = today + timedelta(days=days if read_today else days - 1)
        return Forecast(
            pages_left=pages_left,
            pages_per_day=ceil(pace) if finish_by else max(1, round(pace)),
            days=days,
            finish_on=finish_by or last_day,
        )

    @staticmethod
    def _validate_day(day: date | None) -> None:
        if day and day > datetime.now(UTC).date() + timedelta(days=1):
            raise BusinessLogicError(
                f"{day.day} {day:%B %Y} is still to come, so nothing was saved."
            )

    @staticmethod
    def _validate_pages(pages: int) -> None:
        # Page counts can come straight from the LLM's tool arguments.
        if not isinstance(pages, int):
            raise BusinessLogicError("The number of pages must be a whole number.")
        if pages < 0:
            raise BusinessLogicError("The number of pages can't be negative.")
        if pages > _MAX_PAGES:
            raise BusinessLogicError(
                f"The number of pages can't be more than {_MAX_PAGES:,}."
            )

    @classmethod
    def _page_reached(cls, book: Book, pages_left: int) -> int:
        cls._validate_pages(pages_left)
        if pages_left > book.page_count:
            raise BusinessLogicError(
                f"'{book.title}' only has {book.page_count} pages in total."
            )
        return book.page_count - pages_left

    @classmethod
    def _amount(
        cls, book: Book, action: str, pages: int | None, percentage: float | None
    ) -> int:
        if pages is None and percentage is None:
            raise BusinessLogicError(
                f"How many pages of '{book.title}'? A number or a percentage works."
            )

        if pages is None:
            if not 0 <= percentage <= 100:
                raise BusinessLogicError("A percentage must be between 0 and 100.")
            if not book.page_count:
                raise BusinessLogicError(
                    f"The total page count for '{book.title}' is unknown, so a "
                    "percentage can't be converted. Use a page number instead."
                )
            pages = int(percentage / 100 * book.page_count)

        cls._validate_pages(pages)
        if pages == 0 and action in ("add", "reduce"):
            raise BusinessLogicError("The number of pages must be greater than zero.")
        return pages
