import logging
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from app.core.exceptions import ExternalServiceError
from app.interfaces.client_interfaces import IBookSearchClient
from app.interfaces.repository_interfaces import (
    IBookRepository,
    IReadingRepository,
    IUserRepository,
)
from app.schemas.models import Book, User

logger = logging.getLogger(__name__)

# A day longer than the 7-day token, so a guest is never deleted mid-session.
GUEST_LIFETIME = timedelta(days=8)

# title, author surname, fraction read, days since it was last read
SAMPLE_BOOKS = [
    ("Atomic Habits", "Clear", 0.52, 3),
    ("The Hobbit", "Tolkien", 0.80, 1),
    ("Dune", "Herbert", 0.15, 0),
]
# Shorter results are usually summaries and study guides.
_MIN_PAGES = 100


class DemoService:
    """Creates throwaway accounts so visitors can try the app without signing up."""

    def __init__(
        self,
        user_repo: IUserRepository,
        book_repo: IBookRepository,
        reading_repo: IReadingRepository,
        search_client: IBookSearchClient,
    ):
        self._users = user_repo
        self._books = book_repo
        self._reading = reading_repo
        self._search = search_client

    async def create_guest(self) -> User:
        now = datetime.now(UTC)
        await self._users.delete_guests_created_before(now - GUEST_LIFETIME)
        guest = await self._users.create(f"guest-{uuid4().hex}@guest.readledger.in", None)

        for title, author, fraction, days_ago in SAMPLE_BOOKS:
            book = await self._find(title, author)
            if book:
                await self._reading.create_session(
                    guest.id,
                    book.id,
                    round(book.page_count * fraction),
                    now - timedelta(days=days_ago),
                )
        return guest

    async def _find(self, title: str, author: str) -> Book | None:
        """The catalogue first; Google Books only until each title is stored once."""

        def matches(book: Book) -> bool:
            return (
                book.title.lower().startswith(title.lower())
                and any(author.lower() in name.lower() for name in book.authors)
                and book.page_count >= _MIN_PAGES
            )

        stored = await self._books.get_by_title(title)
        if stored and matches(stored):
            return stored

        try:
            results = await self._search.search_books(f"{title} {author}")
        except ExternalServiceError:
            # A demo with fewer sample books beats no demo.
            logger.warning("Demo book %r could not be looked up", title, exc_info=True)
            return None

        found = next((book for book in results if matches(book)), None)
        if not found:
            return None
        existing = await self._books.get_by_google_volume_id(found.google_books_id)
        return existing or await self._books.create(found)
