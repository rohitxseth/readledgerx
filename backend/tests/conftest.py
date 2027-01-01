"""Shared fixtures and fake implementations for testing.

The fakes here satisfy the Protocol interfaces via structural typing —
no inheritance from the production classes. That's the whole point of
using Protocol instead of ABC.
"""

import os

# Settings refuses to start without a real JWT_SECRET_KEY (see app/config/settings.py).
# Tests must not depend on a developer's .env, so supply a throwaway value here —
# before any app module is imported. It is never used to sign anything real.
os.environ.setdefault("JWT_SECRET_KEY", "test-only-secret-not-used-in-production-0123456789")

import uuid
from contextlib import asynccontextmanager
from copy import deepcopy
from datetime import UTC, datetime, timedelta

from app.schemas.models import (
    Book,
    BookProgress,
    DailyPages,
    LoginCode,
    ReadingSession,
    UndoneChange,
    User,
)

# Base for the fake's monotonic created_at values.
_EPOCH = datetime(2020, 1, 1, tzinfo=UTC)


# ---------------------------------------------------------------------------
# Fake repositories
# ---------------------------------------------------------------------------

class FakeBookRepository:
    """In-memory book store. Satisfies IBookRepository structurally."""

    def __init__(self, books: list[Book] | None = None):
        self._books: dict[uuid.UUID, Book] = {}
        self._by_title: dict[str, Book] = {}
        self._by_volume_id: dict[str, Book] = {}
        self.tracked: dict[uuid.UUID, list[Book]] = {}
        for b in (books or []):
            self._index(b)

    def _index(self, book: Book):
        self._books[book.id] = book
        self._by_title[book.title.lower()] = book
        if book.google_books_id:
            self._by_volume_id[book.google_books_id] = book

    async def get_by_id(self, book_id: uuid.UUID) -> Book | None:
        return self._books.get(book_id)

    async def get_by_title(self, title: str) -> Book | None:
        """Best substring match, ranked the way the real repository ranks:
        exact title first, then prefix, then the shortest remaining title."""
        needle = title.lower().strip()
        matches = [(k, b) for k, b in self._by_title.items() if needle in k]
        if not matches:
            return None

        def rank(item):
            key, book = item
            if key == needle:
                return (0, len(book.title))
            if key.startswith(needle):
                return (1, len(book.title))
            return (2, len(book.title))

        return min(matches, key=rank)[1]

    async def get_tracked(self, user_id: uuid.UUID) -> list[Book]:
        return self.tracked.get(user_id, [])

    async def get_by_google_volume_id(self, google_volume_id: str) -> Book | None:
        return self._by_volume_id.get(google_volume_id)

    async def create(self, book: Book) -> Book:
        self._index(book)
        return book


class FakeSearchClient:
    """Returns canned results. Satisfies IBookSearchClient structurally."""

    def __init__(self, results: list[Book] | None = None):
        self.results = results or []
        self.last_query = None
        self.last_volume_id = None

    async def search_books(self, query: str, search_by=None, max_results=10) -> list[Book]:
        self.last_query = query
        return self.results

    async def get_volume(self, volume_id: str) -> Book | None:
        """Exact lookup against the same canned catalogue."""
        self.last_volume_id = volume_id
        return next((b for b in self.results if b.google_books_id == volume_id), None)


class FakeReadingRepository:
    """Tracks sessions in memory. Satisfies IReadingRepository structurally.

    *page_counts* and *titles* let a test give books different totals and
    names, which is what makes ranking by percentage distinguishable from
    ranking by raw pages. Both default to the old fixed values.
    """

    def __init__(self, page_counts: dict | None = None, titles: dict | None = None):
        self._sessions: list[ReadingSession] = []
        self._removals: list[tuple] = []
        self._page_counts = page_counts or {}
        self._titles = titles or {}
        # Strictly increasing stand-in for the DB's created_at default, so
        # insertion order is deterministic instead of racing the wall clock.
        self._seq = 0

    async def create_session(self, user_id, book_id, pages_read, session_date=None):
        self._seq += 1
        s = ReadingSession(
            id=uuid.uuid4(),
            user_id=user_id,
            book_id=book_id,
            pages_read=pages_read,
            session_date=session_date or datetime.now(UTC),
            created_at=_EPOCH + timedelta(seconds=self._seq),
        )
        self._sessions.append(s)
        return s

    async def get_book_progress(self, user_id, book_id) -> BookProgress | None:
        owned = [
            s for s in self._sessions
            if s.user_id == user_id and s.book_id == book_id
        ]
        if not owned:
            return None

        total = sum(s.pages_read for s in owned)
        total_pages = self._page_counts.get(book_id, 300)
        # Mirrors the real repository: MAX(read_on) is date-granular, while
        # MAX(created_at) keeps the sub-day ordering.
        last_read = max(s.session_date.date() for s in owned)
        last_session_at = max(s.created_at for s in owned)
        return BookProgress(
            book_id=book_id,
            title=self._titles.get(book_id, "Test Book"),
            authors=["Author"],
            total_pages=total_pages,
            pages_read=total,
            progress_percentage=round((total / total_pages) * 100, 2),
            last_read_date=last_read,
            last_session_at=last_session_at,
        )

    async def get_all_progress(self, user_id) -> list[BookProgress]:
        book_ids = {s.book_id for s in self._sessions if s.user_id == user_id}
        results = []
        for bid in book_ids:
            p = await self.get_book_progress(user_id, bid)
            if p:
                results.append(p)
        return results

    async def get_recent_sessions(self, user_id, limit) -> list[ReadingSession]:
        read = [s for s in self._sessions if s.user_id == user_id and s.pages_read > 0]
        return sorted(read, key=lambda s: s.created_at, reverse=True)[:limit]

    async def get_daily_pages(self, user_id, start, end, book_id=None) -> list[DailyPages]:
        totals = {}
        for s in self._sessions:
            read_on = s.session_date.date()
            if (
                s.user_id == user_id
                and s.pages_read
                and (book_id is None or s.book_id == book_id)
                and (start is None or read_on >= start)
                and read_on <= end
            ):
                key = (self._titles.get(s.book_id, "Test Book"), read_on)
                totals[key] = totals.get(key, 0) + s.pages_read
        return [
            DailyPages(title=title, read_on=read_on, pages=pages)
            for (title, read_on), pages in totals.items()
        ]

    def _keep(self, user_id, book_id, action, sessions):
        self._seq += 1
        when = _EPOCH + timedelta(seconds=self._seq)
        self._removals.append((when, user_id, book_id, action, sessions))

    @asynccontextmanager
    async def atomic(self):
        before = deepcopy((self._sessions, self._removals))
        try:
            yield
        except Exception:
            self._sessions, self._removals = before
            raise

    async def reduce_reading_progress(self, user_id, book_id, pages_to_reduce, action="reduce"):
        owned = [s for s in self._sessions if s.user_id == user_id and s.book_id == book_id]
        changed, remaining = [], pages_to_reduce
        for s in sorted(owned, key=lambda s: (s.session_date, s.created_at), reverse=True):
            if not remaining:
                break
            changed.append(s.model_copy())
            taken = min(s.pages_read, remaining)
            s.pages_read -= taken
            remaining -= taken
            if not s.pages_read:
                self._sessions.remove(s)
        self._keep(user_id, book_id, action, changed)
        return pages_to_reduce - remaining

    async def set_reading_progress(self, user_id, book_id, target_pages, session_date=None):
        progress = await self.get_book_progress(user_id, book_id)
        difference = target_pages - (progress.pages_read if progress else 0)
        if difference > 0:
            await self.create_session(user_id, book_id, difference, session_date)
        elif difference < 0:
            await self.reduce_reading_progress(user_id, book_id, -difference, "set")
        elif progress:
            self._keep(user_id, book_id, "set", [])

    async def undo_last_change(self, user_id) -> UndoneChange | None:
        owned = [s for s in self._sessions if s.user_id == user_id]
        latest = max(owned, key=lambda s: s.created_at, default=None)
        removals = [r for r in self._removals if r[1] == user_id]
        if removals and (latest is None or removals[-1][0] > latest.created_at):
            self._removals.remove(removals[-1])
            _, _, book_id, action, sessions = removals[-1]
            kept = {s.id for s in sessions}
            self._sessions = [s for s in self._sessions if s.id not in kept] + sessions
            return UndoneChange(action=action, book_id=book_id)
        if latest is None:
            return None
        self._sessions.remove(latest)
        return UndoneChange(action="add", book_id=latest.book_id, session=latest)

    async def remove_book_tracking(self, user_id, book_id) -> int:
        removed = [s for s in self._sessions if s.user_id == user_id and s.book_id == book_id]
        self._sessions = [s for s in self._sessions if s not in removed]
        if removed:
            self._keep(user_id, book_id, "remove", removed)
        return len(removed)


class FakeUserRepository:
    """In-memory users keyed by email. Satisfies IUserRepository structurally."""

    def __init__(self, users: list[User] | None = None):
        self.users = {u.email: u for u in users or []}

    async def get_by_id(self, user_id):
        return next((u for u in self.users.values() if u.id == user_id), None)

    async def get_by_email(self, email):
        return self.users.get(email)

    async def create(self, email, name):
        user = User(
            id=uuid.uuid4(), email=email, created_at=datetime.now(UTC), name=name
        )
        self.users[email] = user
        return user

    async def record_login(self, user_id, name):
        (await self.get_by_id(user_id)).name = name

    async def delete_created_before(self, cutoff, email_domain):
        self.users = {
            email: u
            for email, u in self.users.items()
            if not email.endswith(email_domain) or u.created_at >= cutoff
        }


class FakeLoginCodeRepository:
    def __init__(self):
        self.codes: dict[str, LoginCode] = {}

    async def get(self, email):
        return self.codes.get(email)

    async def save(self, email, code):
        self.codes[email] = code

    async def add_wrong_guess(self, email):
        self.codes[email].wrong_guesses += 1

    async def delete(self, email):
        self.codes.pop(email, None)

    async def delete_sent_before(self, cutoff):
        self.codes = {e: c for e, c in self.codes.items() if c.sent_at >= cutoff}


class FakeEmailClient:
    def __init__(self):
        self.codes: dict[str, str] = {}

    async def send_login_code(self, email, code):
        self.codes[email] = code


class FakeAuditRepository:
    """Records audit rows in a list. Satisfies IAuditRepository structurally."""

    def __init__(self):
        self.records: list[tuple] = []

    async def record(self, user_id, action, details):
        self.records.append((user_id, action, details))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_book(**overrides) -> Book:
    """Quick book factory for tests."""
    defaults = {
        "id": uuid.uuid4(),
        "title": "Dune",
        "authors": ["Frank Herbert"],
        "page_count": 412,
        "published_date": "1965",
        "google_books_id": f"vol_{uuid.uuid4().hex[:8]}",
    }
    defaults.update(overrides)
    return Book(**defaults)


def make_user(**overrides) -> User:
    defaults = {
        "id": uuid.uuid4(),
        "email": "test@example.com",
        "created_at": datetime.now(UTC),
    }
    defaults.update(overrides)
    return User(**defaults)
