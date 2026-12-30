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

SAMPLE_READING = [
    ("Atomic Habits", "3kMB0QEACAAJ", {9: 0.18, 6: 0.2, 3: 0.14}),
    ("The Hobbit", "U799AY3yfqcC", {8: 0.25, 4: 0.3, 1: 0.25}),
    ("Dune", "saONEAAAQBAJ", {1: 0.1, 0: 0.05}),
]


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

        for title, volume_id, fraction_by_days_ago in SAMPLE_READING:
            book = await self._find(title, volume_id)
            if not book:
                continue
            for days_ago, fraction in fraction_by_days_ago.items():
                await self._reading.create_session(
                    guest.id,
                    book.id,
                    round(book.page_count * fraction),
                    now - timedelta(days=days_ago),
                )
        return guest

    async def _find(self, title: str, volume_id: str) -> Book | None:
        """The catalogue first; Google Books only until each title is stored once."""
        stored = await self._books.get_by_google_volume_id(volume_id)
        if stored:
            return stored

        try:
            book = await self._search.get_volume(volume_id)
        except ExternalServiceError:
            # A demo with fewer sample books beats no demo.
            logger.warning("Demo book %r could not be looked up", title, exc_info=True)
            return None
        return await self._books.create(book) if book else None
