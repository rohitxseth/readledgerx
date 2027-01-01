import logging
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from app.core.exceptions import ExternalServiceError
from app.interfaces.repository_interfaces import IReadingRepository, IUserRepository
from app.schemas.models import GUEST_DOMAIN, Book, User
from app.services.book_service import BookService

logger = logging.getLogger(__name__)

DEMO_SESSION = timedelta(minutes=15)
GUEST_LIFETIME = timedelta(days=1)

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
        reading_repo: IReadingRepository,
        books: BookService,
    ):
        self._users = user_repo
        self._reading = reading_repo
        self._books = books

    async def create_guest(self, browser_id: UUID) -> User:
        now = datetime.now(UTC)
        await self._users.delete_created_before(now - GUEST_LIFETIME, GUEST_DOMAIN)
        email = f"{browser_id.hex}+{uuid4().hex}{GUEST_DOMAIN}"
        guest = await self._users.create(email, None)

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
        try:
            return await self._books.resolve_by_volume_id(volume_id)
        except ExternalServiceError:
            # A demo with fewer sample books beats no demo.
            logger.warning("Demo book %r could not be looked up", title, exc_info=True)
            return None
