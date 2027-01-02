"""
The chat agent and the REST API are two adapters over the same services.

Every test runs one operation twice — through a REST route and through the
agent's tool — each against an identical, fresh set of in-memory fakes, and
checks three things:

  1. both adapters called the same service operation(s),
  2. both left the domain in the same state,
  3. both returned the same result (the agent's progress card carries the
     exact JSON the REST route returns).

Nothing here touches a database, the network, or the LLM.
"""

import inspect
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest

from app.chat import tools
from app.chat.suggestions import Suggestions
from app.core.dependencies import (
    get_book_service,
    get_current_user,
    get_reading_service,
)
from app.main import app
from app.services.book_service import BookService
from app.services.reading_service import ReadingService
from tests.conftest import (
    FakeBookRepository,
    FakeReadingRepository,
    FakeSearchClient,
    make_book,
    make_user,
)

# Module-level, so every world shares the same ids and outcomes are comparable.
DUNE = make_book(title="Dune", google_books_id="vol_dune", page_count=412)
HOBBIT = make_book(title="The Hobbit", google_books_id="vol_hobbit", page_count=300)
SAPIENS = make_book(title="Sapiens", google_books_id="vol_sapiens", page_count=400)
USER = make_user()


# ---------------------------------------------------------------------------
# Harness
# ---------------------------------------------------------------------------

class _Spy:
    """Wraps a service and records the public operations an adapter calls.

    Only calls made through the wrapper are seen — the adapter's calls. When a
    service calls its own methods it goes through `self`, so those stay
    invisible, which is exactly the adapter/service boundary under test.
    """

    def __init__(self, target):
        self._target = target
        self.calls: list[tuple[str, tuple, dict]] = []

    def __getattr__(self, name):
        attr = getattr(self._target, name)
        if name.startswith("_") or not inspect.iscoroutinefunction(attr):
            return attr

        async def recorded(*args, **kwargs):
            self.calls.append((name, args, kwargs))
            return await attr(*args, **kwargs)

        return recorded

    @property
    def names(self) -> list[str]:
        return [name for name, _, _ in self.calls]


class _NoOpIntelligence:
    async def normalize_query(self, raw_query):
        return None

    async def select_best_match(self, raw_query, results):
        return results[0] if results else None


class World:
    """One fresh, identical set of fakes and services."""

    def __init__(self, stored=(DUNE, HOBBIT, SAPIENS), catalogue=(DUNE, HOBBIT, SAPIENS)):
        self.book_repo = FakeBookRepository(books=list(stored))
        self.search_client = FakeSearchClient(results=list(catalogue))
        self.reading_repo = FakeReadingRepository(
            page_counts={b.id: b.page_count for b in catalogue},
            titles={b.id: b.title for b in catalogue},
        )
        self.books = _Spy(BookService(self.book_repo, self.search_client, _NoOpIntelligence()))
        self.reading = _Spy(ReadingService(self.reading_repo, self.book_repo))

    async def seed(self, book, pages):
        """Set up state without it counting as an adapter call."""
        await self.reading._target.add_reading_session(USER.id, book.id, pages)

    def state(self):
        """Domain state with no per-run randomness, so worlds are comparable."""
        sessions = sorted((str(s.book_id), s.pages_read) for s in self.reading_repo._sessions)
        stored = sorted(b.google_books_id for b in self.book_repo._books.values())
        return sessions, stored


async def via_rest(world: World, method: str, url: str, **kwargs) -> httpx.Response:
    app.dependency_overrides = {
        get_current_user: lambda: USER,
        get_book_service: lambda: world.books,
        get_reading_service: lambda: world.reading,
    }
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.request(method, url, **kwargs)
    finally:
        app.dependency_overrides = {}


async def via_agent(world: World, monkeypatch, tool: str, args: dict, **more) -> dict:
    monkeypatch.setattr(tools, "get_book_service", lambda conn: world.books)
    monkeypatch.setattr(tools, "get_reading_service", lambda conn: world.reading)
    context = {"conn": None, "user": USER, "metadata": {}, "reading": [], "said": "", "last_log": {}, **more}
    context["suggest"] = Suggestions(context["reading"], {})
    return await tools.execute_tool(tool, args, context)


def _of_type(result: dict, element_type: str) -> list[dict]:
    return [el for el in result["elements"] if el["type"] == element_type]


def card(result: dict) -> dict:
    """The progress card the agent rendered — the JSON it carries."""
    return _of_type(result, "book_progress")[0]["data"]


def text(result: dict) -> str:
    return " ".join(el["content"] for el in _of_type(result, "text"))


# ---------------------------------------------------------------------------
# GET /books/search  ==  search_books
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("author", [{}, {"author": "Frank Herbert"}])
async def test_search(monkeypatch, author):
    rest_world, agent_world = World(), World()

    r = await via_rest(rest_world, "GET", "/books/search", params={"q": "Dune", **author})
    a = await via_agent(agent_world, monkeypatch, "search_books", {"query": "Dune", **author})

    assert r.status_code == 200
    assert rest_world.books.calls == agent_world.books.calls == [
        ("search", ("Dune",), {"search_by": None, "author": author.get("author")})
    ]
    assert [b["title"] for b in r.json()] == [b["title"] for b in _of_type(a, "book_list")[0]["books"]]


async def test_search_rejects_an_empty_query_with_the_same_message(monkeypatch):
    rest_world, agent_world = World(), World()

    r = await via_rest(rest_world, "GET", "/books/search", params={"q": "  "})
    a = await via_agent(agent_world, monkeypatch, "search_books", {"query": "  "})

    assert r.status_code == 400
    assert r.json()["detail"] == text(a) == "Give something to search for."


# ---------------------------------------------------------------------------
# POST /books/track  ==  start_tracking
# ---------------------------------------------------------------------------

async def test_track_by_title(monkeypatch):
    rest_world, agent_world = World(stored=()), World(stored=())

    r = await via_rest(rest_world, "POST", "/books/track", json={"title": "Dune"})
    a = await via_agent(agent_world, monkeypatch, "start_tracking", {"book_title": "Dune"})

    assert r.status_code == 200
    assert rest_world.books.names == agent_world.books.names == ["resolve"]
    assert rest_world.reading.calls == agent_world.reading.calls == [
        ("start_tracking", (USER.id, DUNE.id), {"pages": 0})
    ]
    assert rest_world.state() == agent_world.state() == ([(str(DUNE.id), 0)], ["vol_dune"])
    assert r.json()["created"] is True
    assert r.json()["progress"] == card(a)


async def test_track_by_volume_id(monkeypatch):
    """REST sends the id from a search; the agent's button carries the same id.

    The volume isn't stored yet, so both must fetch that exact volume rather
    than re-resolving the title and risking another edition.
    """
    rest_world, agent_world = World(stored=()), World(stored=())

    r = await via_rest(rest_world, "POST", "/books/track", json={"google_volume_id": "vol_hobbit"})
    payload = {"book_title": "The Hobbit", "google_books_id": "vol_hobbit"}
    a = await via_agent(agent_world, monkeypatch, "start_tracking", payload, clicked=True)

    assert r.status_code == 200
    rest_resolve, agent_resolve = rest_world.books.calls[0], agent_world.books.calls[0]
    assert rest_resolve[2]["volume_id"] == agent_resolve[2]["volume_id"] == "vol_hobbit"
    assert rest_world.search_client.last_volume_id == agent_world.search_client.last_volume_id == "vol_hobbit"
    assert rest_world.state() == agent_world.state()
    assert r.json()["progress"] == card(a)


async def test_the_author_reaches_the_lookup_from_both(monkeypatch):
    rest_world, agent_world = World(), World()
    book = {"title": "Dune", "author": "Frank Herbert"}

    await via_rest(rest_world, "POST", "/books/track", json=book)
    await via_rest(rest_world, "POST", "/reading/log", json={**book, "pages": 5})
    args = {"book_title": "Dune", "author": "Frank Herbert"}
    await via_agent(agent_world, monkeypatch, "start_tracking", args)
    await via_agent(agent_world, monkeypatch, "log_reading", {**args, "pages": 5})

    for world in (rest_world, agent_world):
        assert [kwargs["author"] for _, _, kwargs in world.books.calls] == ["Frank Herbert"] * 2


async def test_tracking_twice_is_idempotent_in_both(monkeypatch):
    rest_world, agent_world = World(), World()
    await rest_world.seed(DUNE, 0)
    await agent_world.seed(DUNE, 0)

    r = await via_rest(rest_world, "POST", "/books/track", json={"title": "Dune"})
    a = await via_agent(agent_world, monkeypatch, "start_tracking", {"book_title": "Dune"})

    assert r.json()["created"] is False
    assert "already tracking" in text(a)
    assert rest_world.state() == agent_world.state() == ([(str(DUNE.id), 0)], sorted(["vol_dune", "vol_hobbit", "vol_sapiens"]))


# ---------------------------------------------------------------------------
# POST /reading/log  ==  log_reading
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("amount, expected_pages", [
    ({"pages": 40}, 40),
    ({"percentage": 25}, 103),      # int(0.25 * 412) — the conversion now lives in the service
    ({"pages_left": 40}, 372),
    ({"on_page": 90}, 90),
])
async def test_log(monkeypatch, amount, expected_pages):
    rest_world, agent_world = World(), World()

    r = await via_rest(rest_world, "POST", "/reading/log", json={"title": "Dune", **amount})
    a = await via_agent(agent_world, monkeypatch, "log_reading", {"book_title": "Dune", **amount})

    assert r.status_code == 200
    assert rest_world.books.names == agent_world.books.names == ["resolve"]
    assert rest_world.reading.calls == agent_world.reading.calls == [(
        "log_reading", (USER.id, DUNE.id),
        {
            "action": "add", "pages": amount.get("pages"), "percentage": amount.get("percentage"),
            "pages_left": amount.get("pages_left"), "on_page": amount.get("on_page"),
            "session_date": None,
        },
    )]
    assert rest_world.state() == agent_world.state()
    assert r.json()["pages"] == expected_pages
    assert r.json()["progress"] == card(a)


async def test_both_log_to_the_edition_the_reader_tracks(monkeypatch):
    edition = make_book(title="The Hobbit", google_books_id="vol_hobbit_2", page_count=329)
    stored = catalogue = (edition, DUNE, HOBBIT, SAPIENS)
    rest_world, agent_world = World(stored, catalogue), World(stored, catalogue)
    for world in (rest_world, agent_world):
        world.book_repo.tracked = {USER.id: [edition]}
        await world.seed(edition, 100)

    r = await via_rest(rest_world, "POST", "/reading/log", json={"title": "The Hobbit", "pages": 10})
    a = await via_agent(agent_world, monkeypatch, "log_reading", {"book_title": "The Hobbit", "pages": 10})

    assert r.json()["progress"] == card(a)
    assert (card(a)["pages_read"], card(a)["total_pages"]) == (110, 329)


@pytest.mark.parametrize("book, state", [
    (DUNE, [(DUNE, 40), (DUNE, 30)]),
    (HOBBIT, [(DUNE, 40), (HOBBIT, 30)]),
])
async def test_replacing_the_last_entry(monkeypatch, book, state):
    rest_world, agent_world = World(), World()
    for world in (rest_world, agent_world):
        await world.seed(DUNE, 40)
        await world.seed(DUNE, 20)
    entry = {"action": "replace", "pages": 30}

    r = await via_rest(rest_world, "POST", "/reading/log", json={"title": book.title, **entry})
    a = await via_agent(agent_world, monkeypatch, "log_reading", {"book_title": book.title, **entry})

    assert rest_world.state() == agent_world.state()
    assert rest_world.state()[0] == sorted((str(b.id), pages) for b, pages in state)
    assert r.json()["progress"] == card(a)
    assert text(a) == f"Changed your last entry to **30 pages** of **'{book.title}'**."


async def test_a_replacement_that_does_not_fit_changes_nothing(monkeypatch):
    rest_world, agent_world = World(), World()
    for world in (rest_world, agent_world):
        await world.seed(DUNE, 40)
        await world.seed(DUNE, 20)
    before = rest_world.state()
    entry = {"action": "replace", "pages": 500}

    r = await via_rest(rest_world, "POST", "/reading/log", json={"title": "Dune", **entry})
    a = await via_agent(agent_world, monkeypatch, "log_reading", {"book_title": "Dune", **entry})

    assert r.status_code == 400
    assert r.json()["detail"] == text(a)
    assert "only has 372 pages left" in text(a)
    assert rest_world.state() == agent_world.state() == before


@pytest.mark.parametrize("right, named", [
    ({"pages": 30}, "30 pages"), ({"on_page": 30}, "page 30"), ({"percentage": 50}, "page 150"),
])
async def test_a_correction_says_what_it_changed_to(monkeypatch, right, named):
    world = World()
    await world.seed(DUNE, 20)
    a = await via_agent(
        world, monkeypatch, "log_reading", {"book_title": "The Hobbit", "action": "replace", **right}
    )
    assert text(a) == f"Changed your last entry to **{named}** of **'The Hobbit'**."


@pytest.mark.parametrize("already_read", [0, 25])
async def test_a_book_added_by_mistake_is_swapped_for_the_right_one(monkeypatch, already_read):
    rest_world, agent_world = World(), World()
    for world in (rest_world, agent_world):
        if already_read:
            await world.seed(HOBBIT, already_read)
        await world.seed(DUNE, 0)
    entry = {"action": "replace"}

    r = await via_rest(rest_world, "POST", "/reading/log", json={"title": "The Hobbit", **entry})
    a = await via_agent(agent_world, monkeypatch, "log_reading", {"book_title": "The Hobbit", **entry})

    assert rest_world.state() == agent_world.state()
    assert rest_world.state()[0] == [(str(HOBBIT.id), already_read)]
    assert r.json()["progress"] == card(a)
    assert text(a) == "Changed your last entry: **'The Hobbit'** is on your list."
    offered = [chip["label"] for chip in a["suggestions"] if isinstance(chip, dict)]
    assert ("Undo that" in offered) == (not already_read)


async def test_a_dated_log_names_the_day(monkeypatch):
    a = await via_agent(
        World(), monkeypatch, "log_reading", {"book_title": "Dune", "pages": 12, "date": "2026-12-20"}
    )
    assert text(a) == "Logged **12 pages** of **'Dune'** for 20 December."


@pytest.mark.parametrize("tool, basis, reply", [
    ("log_reading", "plan_or_opinion", "you haven't said how far you read"),
    ("log_reading", "someone_else", "only your own reading"),
    ("log_reading", "gave_up", "Do you want it off your list?"),
    ("start_tracking", "considering", "Do you want it on your list?"),
    ("start_tracking", "no_such_position", "which book?"),
])
async def test_the_agent_saves_only_what_they_read_or_asked_for(monkeypatch, tool, basis, reply):
    world = World()
    await world.seed(DUNE, 40)
    before = world.state()

    a = await via_agent(world, monkeypatch, tool, {"basis": basis, "book_title": "Dune", "pages": 100})

    assert reply in text(a)
    assert world.books.names == world.reading.names == []
    assert world.state() == before


@pytest.mark.parametrize("basis, in_words", [("asked_to_see", False), ("asked_a_question", True)])
async def test_a_question_about_their_books_needs_no_cards(monkeypatch, basis, in_words):
    a = await via_agent(World(), monkeypatch, "show_progress", {"basis": basis})
    assert a["in_words"] is in_words


@pytest.mark.parametrize("body, status, message", [
    ({"pages": 500}, 400, "'Dune' only has 412 pages left (0/412 read). Try logging 412 pages instead."),
    ({}, 400, "How many pages of 'Dune'? A number or a percentage works."),
    ({"percentage": 150}, 400, "A percentage must be between 0 and 100."),
    ({"pages": -5}, 400, "The number of pages can't be negative."),
    ({"action": "reduce", "pages": 5}, 400, "No pages have been logged for 'Dune' yet."),
])
async def test_log_rule_violations_are_identical(monkeypatch, body, status, message):
    """One rule, one message — whether it surfaces as an HTTP error or a chat reply."""
    rest_world, agent_world = World(), World()

    r = await via_rest(rest_world, "POST", "/reading/log", json={"title": "Dune", **body})
    a = await via_agent(agent_world, monkeypatch, "log_reading", {"book_title": "Dune", **body})

    assert r.status_code == status
    assert r.json()["detail"] == text(a) == message
    assert rest_world.state() == agent_world.state()  # nothing was written in either


async def test_unknown_book_is_a_404_and_a_not_found_reply(monkeypatch):
    rest_world, agent_world = World(stored=(), catalogue=()), World(stored=(), catalogue=())

    r = await via_rest(rest_world, "POST", "/reading/log", json={"title": "Nonexistent", "pages": 5})
    a = await via_agent(agent_world, monkeypatch, "log_reading", {"book_title": "Nonexistent", "pages": 5})

    assert r.status_code == 404
    assert rest_world.books.names == agent_world.books.names == ["resolve"]
    assert rest_world.reading.calls == agent_world.reading.calls == []
    assert r.json()["detail"] == text(a) == "Couldn't find a book matching 'Nonexistent'."


# ---------------------------------------------------------------------------
# DELETE /reading/last  ==  undo_last_log
# ---------------------------------------------------------------------------

async def test_undo_last_log(monkeypatch):
    rest_world, agent_world = World(), World()
    for world in (rest_world, agent_world):
        await world.seed(DUNE, 40)
        await world.seed(HOBBIT, 25)      # the newest entry — the one undone

    r = await via_rest(rest_world, "DELETE", "/reading/last")
    a = await via_agent(agent_world, monkeypatch, "undo_last_log", {})

    assert r.status_code == 200
    assert rest_world.reading.calls == agent_world.reading.calls == [("undo_last_log", (USER.id,), {})]
    assert rest_world.state() == agent_world.state() == ([(str(DUNE.id), 40)], sorted(["vol_dune", "vol_hobbit", "vol_sapiens"]))
    assert r.json()["session"]["pages_read"] == 25
    assert "25 pages" in text(a) and "The Hobbit" in text(a)


@pytest.mark.parametrize("change", [{"action": "reduce", "pages": 12}, {"on_page": 5}, {"action": "remove"}])
async def test_undo_puts_a_book_back(monkeypatch, change):
    rest_world, agent_world = World(), World()
    for world in (rest_world, agent_world):
        await world.seed(DUNE, 40)
        await world.seed(HOBBIT, 25)
    before = rest_world.state()

    await via_rest(rest_world, "POST", "/reading/log", json={"title": "Dune", **change})
    await via_agent(agent_world, monkeypatch, "log_reading", {"book_title": "Dune", **change})
    assert rest_world.state() == agent_world.state() != before
    r = await via_rest(rest_world, "DELETE", "/reading/last")
    a = await via_agent(agent_world, monkeypatch, "undo_last_log", {})

    assert rest_world.state() == agent_world.state() == before
    assert r.json()["session"] is None
    assert r.json()["progress"] == card(a)
    assert text(a) == "Undone: **'Dune'** is back to where it was."


@pytest.mark.parametrize("change, corrected, says", [
    ({"action": "reduce", "pages": 12}, {"pages": 12}, "Reduced progress by **12 pages** for **'The Hobbit'**."),
    ({"on_page": 20}, {"on_page": 20}, "Changed your last entry to **page 20** of **'The Hobbit'**."),
    ({"action": "remove"}, {}, "Removed **'The Hobbit'** from your tracking list."),
])
async def test_a_change_to_the_wrong_book_moves_to_the_right_one(monkeypatch, change, corrected, says):
    rest_world, agent_world = World(), World()
    for world in (rest_world, agent_world):
        await world.seed(DUNE, 40)
        await world.seed(HOBBIT, 25)
    corrected = {"action": "replace", **corrected}

    await via_rest(rest_world, "POST", "/reading/log", json={"title": "Dune", **change})
    await via_agent(agent_world, monkeypatch, "log_reading", {"book_title": "Dune", **change})
    r = await via_rest(rest_world, "POST", "/reading/log", json={"title": "The Hobbit", **corrected})
    a = await via_agent(agent_world, monkeypatch, "log_reading", {"book_title": "The Hobbit", **corrected})

    assert rest_world.state() == agent_world.state()
    assert (str(DUNE.id), 40) in rest_world.state()[0]
    assert r.json()["restored"]["pages_read"] == 40
    assert text(a) == f"{says} **'Dune'** is back on page 40."


async def test_removing_a_book_that_is_not_there_says_so(monkeypatch):
    rest_world, agent_world = World(), World()

    r = await via_rest(rest_world, "POST", "/reading/log", json={"title": "Dune", "action": "remove"})
    a = await via_agent(agent_world, monkeypatch, "log_reading", {"book_title": "Dune", "action": "remove"})

    assert rest_world.state() == agent_world.state()
    assert r.json()["sessions_removed"] == 0
    assert text(a) == "**'Dune'** isn't on your list. \"Undo that\" brings back a book you just removed."


async def test_nothing_to_undo(monkeypatch):
    rest_world, agent_world = World(), World()

    r = await via_rest(rest_world, "DELETE", "/reading/last")
    a = await via_agent(agent_world, monkeypatch, "undo_last_log", {})

    assert r.status_code == 404
    assert r.json()["detail"] == text(a) == "There's nothing to undo — no reading has been logged yet."


# ---------------------------------------------------------------------------
# GET /progress  ==  show_progress
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("query", [
    {"sort_by": "pages_read", "limit": 1},
    {"sort_by": "percent_complete", "filter": "in_progress", "limit": 1},
    {"sort_by": "last_read"},
    {},
])
async def test_progress(monkeypatch, query):
    rest_world, agent_world = World(), World()
    for world in (rest_world, agent_world):
        await world.seed(DUNE, 300)       # most pages
        await world.seed(HOBBIT, 280)     # highest percentage (93%)
        await world.seed(SAPIENS, 50)     # logged last

    r = await via_rest(rest_world, "GET", "/progress", params=query)
    a = await via_agent(agent_world, monkeypatch, "show_progress", dict(query))

    assert r.status_code == 200
    assert rest_world.reading.calls == agent_world.reading.calls == [(
        "get_all_progress", (USER.id,),
        {"filter_by": query.get("filter"), "sort_by": query.get("sort_by"), "limit": query.get("limit")},
    )]
    agent_books = [card(a)] if _of_type(a, "book_progress") else _of_type(a, "book_list")[0]["books"]
    assert r.json() == agent_books


async def test_stats(monkeypatch):
    rest_world, agent_world = World(), World()
    for world in (rest_world, agent_world):
        await world.seed(DUNE, 40)
        await world.seed(HOBBIT, 25)

    r = await via_rest(rest_world, "GET", "/reading/stats", params={"period": "today"})
    a = await via_agent(agent_world, monkeypatch, "reading_stats", {"period": "today"})

    assert r.status_code == 200
    assert rest_world.reading.calls == agent_world.reading.calls == [
        ("get_stats", (USER.id,), {
            "period": "today", "book_id": None, "pages_per_day": None, "finish_by": None,
        })
    ]
    assert r.json()["pages"] == 65
    assert "**65 pages** today" in text(a)


async def test_stats_for_one_book(monkeypatch):
    rest_world, agent_world = World(), World()
    for world in (rest_world, agent_world):
        await world.seed(DUNE, 40)
        await world.seed(HOBBIT, 25)

    r = await via_rest(rest_world, "GET", "/reading/stats", params={"book_id": str(DUNE.id)})
    a = await via_agent(agent_world, monkeypatch, "reading_stats", {"book_title": "Dune"})

    assert rest_world.reading.calls == agent_world.reading.calls == [
        ("get_stats", (USER.id,), {
            "period": "this_week", "book_id": DUNE.id, "pages_per_day": None, "finish_by": None,
        })
    ]
    assert r.json()["progress"]["pages_read"] == 40
    assert r.json()["forecast"]["pages_left"] == 372
    assert "the last 372" in text(a)


@pytest.mark.parametrize("question", [
    {"pages_per_day": 31},
    {"finish_by": (datetime.now(UTC) + timedelta(days=12)).date().isoformat()},
])
async def test_a_pace_or_deadline_gives_the_same_estimate(monkeypatch, question):
    rest_world, agent_world = World(), World()
    for world in (rest_world, agent_world):
        await world.seed(DUNE, 40)

    r = await via_rest(
        rest_world, "GET", "/reading/stats", params={"book_id": str(DUNE.id), **question}
    )
    a = await via_agent(
        agent_world, monkeypatch, "reading_stats", {"book_title": "Dune", **question}
    )

    assert rest_world.reading.calls == agent_world.reading.calls
    finish = date.fromisoformat(r.json()["forecast"]["finish_on"])
    assert finish == datetime.now(UTC).date() + timedelta(days=12)
    assert r.json()["forecast"]["pages_per_day"] == 31
    assert f"**{finish.day} {finish:%B %Y}**" in text(a)


async def test_stats_for_an_unread_book_give_the_same_message(monkeypatch):
    rest_world, agent_world = World(), World()

    r = await via_rest(rest_world, "GET", "/reading/stats", params={"book_id": str(DUNE.id)})
    a = await via_agent(agent_world, monkeypatch, "reading_stats", {"book_title": "Dune"})

    assert r.status_code == 400
    assert r.json()["detail"] == text(a) == "No pages have been logged for 'Dune' yet."


# ---------------------------------------------------------------------------
# The REST routes enforce JWT auth, like the chat endpoints
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("method, url, kwargs", [
    ("GET", "/books/search", {"params": {"q": "Dune"}}),
    ("POST", "/books/track", {"json": {"title": "Dune"}}),
    ("POST", "/reading/log", {"json": {"title": "Dune", "pages": 5}}),
    ("DELETE", "/reading/last", {}),
    ("GET", "/reading/stats", {}),
    ("GET", "/progress", {}),
])
async def test_routes_require_a_token(method, url, kwargs):
    world = World()
    app.dependency_overrides = {
        get_book_service: lambda: world.books,
        get_reading_service: lambda: world.reading,
    }
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            r = await client.request(method, url, **kwargs)
    finally:
        app.dependency_overrides = {}

    assert r.status_code in (401, 403)
    assert world.books.calls == world.reading.calls == []
