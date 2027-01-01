"""One-click demo accounts: seeded, isolated, and cleaned up."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx

from app.config.settings import settings
from app.core.dependencies import get_auth_service, get_demo_service
from app.core.exceptions import ExternalServiceError
from app.integrations.google_books import GoogleBooksClient
from app.main import app
from app.services.auth_service import AuthService
from app.services.book_service import BookService
from app.services.demo_service import SAMPLE_READING, DemoService
from app.services.token_service import TokenService
from tests.conftest import (
    FakeBookRepository,
    FakeEmailClient,
    FakeLoginCodeRepository,
    FakeReadingRepository,
    FakeSearchClient,
    FakeUserRepository,
    make_book,
    make_user,
)

BROWSER = uuid4()
VOLUME_IDS = {title: volume_id for title, volume_id, _ in SAMPLE_READING}
DUNE = make_book(title="Dune", google_books_id=VOLUME_IDS["Dune"], page_count=400)
HOBBIT = make_book(title="The Hobbit", google_books_id=VOLUME_IDS["The Hobbit"], page_count=300)
HABITS = make_book(title="Atomic Habits", google_books_id=VOLUME_IDS["Atomic Habits"], page_count=200)
OTHER_DUNE = make_book(title="Dune", google_books_id="another_edition")


class _Down:
    async def get_volume(self, volume_id):
        raise ExternalServiceError("Google Books", "Rate limit exceeded.")


def _service(stored=(), found=(), users=None, search=None):
    books = FakeBookRepository(books=list(stored))
    reading = FakeReadingRepository()
    users = users or FakeUserRepository()
    search = search or FakeSearchClient(results=list(found))
    service = DemoService(users, reading, BookService(books, search, intelligence=None))
    return service, users, books, reading, search


async def test_a_guest_starts_with_reading_in_progress():
    service, _, _, reading, search = _service(stored=[DUNE, HOBBIT, HABITS])
    guest = await service.create_guest(BROWSER)

    pages = Counter()
    for session in reading._sessions:
        pages[session.book_id] += session.pages_read
    assert pages == {DUNE.id: 60, HOBBIT.id: 240, HABITS.id: 104}
    assert {s.user_id for s in reading._sessions} == {guest.id}
    assert search.last_volume_id is None  # stored books cost no Google quota


async def test_missing_books_are_found_once_and_kept():
    service, _, books, reading, _ = _service(found=[OTHER_DUNE, DUNE])
    await service.create_guest(BROWSER)

    assert list(books._books) == [DUNE.id]
    assert {s.book_id for s in reading._sessions} == {DUNE.id}


async def test_the_demo_still_starts_when_google_books_is_down():
    service, _, _, reading, _ = _service(stored=[DUNE], search=_Down())
    await service.create_guest(BROWSER)
    assert {s.book_id for s in reading._sessions} == {DUNE.id}


async def test_the_sample_reading_is_spread_over_recent_days():
    service, _, _, reading, _ = _service(stored=[DUNE, HOBBIT, HABITS])
    await service.create_guest(BROWSER)

    today = datetime.now(UTC).date()
    days_ago = {(today - s.session_date.date()).days for s in reading._sessions}
    assert min(days_ago) == 0 and len(days_ago) > 3


async def test_only_expired_guests_are_deleted():
    old = datetime.now(UTC) - timedelta(days=30)
    users = FakeUserRepository(
        [
            make_user(email="old@guest.readledger.in", created_at=old),
            make_user(email="new@guest.readledger.in"),
            make_user(email="member@example.com", created_at=old),
        ]
    )
    service, *_ = _service(users=users)
    guest = await service.create_guest(BROWSER)
    assert set(users.users) == {
        "new@guest.readledger.in",
        "member@example.com",
        guest.email,
    }


async def test_guests_from_one_browser_are_separate_but_share_their_usage():
    service, *_ = _service()
    first, second = [await service.create_guest(BROWSER) for _ in range(2)]
    other = await service.create_guest(uuid4())
    assert first.email != second.email
    assert first.usage_id == second.usage_id != other.usage_id


def test_a_guest_from_before_browsers_were_counted_still_has_their_own_usage():
    old, older = (make_user(email=f"guest-{n}@guest.readledger.in") for n in (1, 2))
    assert old.usage_id != older.usage_id


def test_an_account_is_counted_by_its_id_whatever_its_address():
    member = make_user(email="reader+books@example.com")
    assert member.usage_id == str(member.id)


async def test_the_demo_route_signs_the_visitor_in_as_a_new_guest():
    service, users, *_ = _service(stored=[DUNE])
    app.dependency_overrides = {
        get_demo_service: lambda: service,
        get_auth_service: lambda: AuthService(
            FakeLoginCodeRepository(), FakeEmailClient(), TokenService()
        ),
    }
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test"
        ) as client:
            first = (await client.post("/auth/demo")).json()
            again = {"browser_id": first["browser_id"]}
            second = (await client.post("/auth/demo", json=again)).json()
            stranger = (await client.post("/auth/demo", json={})).json()
            broken = await client.post("/auth/demo", json={"browser_id": "x"})
    finally:
        app.dependency_overrides = {}
    assert first["token"] and first["user_id"] != second["user_id"]
    assert first["browser_id"] == second["browser_id"] != stranger["browser_id"]
    assert broken.status_code == 422
    assert len(users.users) == 3


async def test_the_google_key_never_appears_in_a_url(monkeypatch):
    """httpx logs request URLs, so a key in one ends up in the server log."""
    seen = []

    def respond(request):
        seen.append(request)
        return httpx.Response(200, json={"items": []})

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **kw: client(transport=httpx.MockTransport(respond), **kw),
    )
    monkeypatch.setattr(settings, "google_books_api_key", "secret-key")
    await GoogleBooksClient().search_books("dune")

    assert "secret-key" not in str(seen[0].url)
    assert seen[0].headers["x-goog-api-key"] == "secret-key"
